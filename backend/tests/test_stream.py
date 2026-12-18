import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
from dataclasses import asdict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.domain.pipeline import process
from app.domain.models import Frame, Observation
from app.ingest.scenarios import load_scenario
from app.persistence.store import Store, owner_from_token


class StreamTests(unittest.TestCase):
    def test_incremental_http_persistence_and_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            probe = socket.socket(); probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]; probe.close()
            env = {**os.environ, "LOCAL_DB_PATH": os.path.join(temp, "stream.db"), "DATABASE_URL": ""}
            server = subprocess.Popen([os.sys.executable, "-m", "uvicorn", "app.api.main:app",
                                       "--host", "127.0.0.1", "--port", str(port), "--log-level", "error"],
                                      env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            base = f"http://127.0.0.1:{port}"

            def call(path, method="GET", payload=None, token="stream-session-owner-123"):
                req = Request(base + path, data=json.dumps(payload).encode() if payload is not None else None,
                              method=method, headers={"X-Session-Token": token, "Content-Type": "application/json"})
                with urlopen(req, timeout=15) as response:
                    return json.load(response)

            try:
                for _ in range(50):
                    try:
                        if call("/ready")["status"] == "ready": break
                    except URLError: time.sleep(.1)
                else: self.fail("API did not start")
                authored = load_scenario("security")
                feed = call("/stream-scenarios/security/frames")["frames"]
                self.assertEqual(len(feed), 4)
                created = call("/streams", "POST", {"scenario": "security"})
                run_id = created["run_id"]
                self.assertEqual(created["status"], "processing")
                with self.assertRaises(HTTPError) as hidden:
                    call(f"/runs/{run_id}", token="different-stream-session-456")
                self.assertEqual(hidden.exception.code, 404); hidden.exception.close()
                for i in range(3):
                    response = call(f"/streams/{run_id}/frames", "POST", feed[i])
                    self.assertEqual(response["received_frames"], i + 1)
                    self.assertFalse(response["duplicate"])
                    self.assertGreaterEqual(response["processing_ms"], 0)
                    self.assertEqual(len(response["new_alerts"]), 1 if i == 2 else 0)
                    if i == 2:
                        print(f"stream_alert_probe: frame=s3 observation_s=120 processing_ms={response['processing_ms']} remaining_frames=1")
                other_token = "independent-reviewer-session-456"
                other_id = call("/streams", "POST", {"scenario": "security"}, token=other_token)["run_id"]
                call(f"/streams/{other_id}/frames", "POST", feed[0], token=other_token)
                self.assertEqual(call(f"/runs/{other_id}/frames", token=other_token)["total"], 1)
                self.assertEqual(call(f"/runs/{run_id}/frames")["total"], 3)
                with self.assertRaises(HTTPError) as hidden_other:
                    call(f"/runs/{other_id}")
                self.assertEqual(hidden_other.exception.code, 404); hidden_other.exception.close()
                self.assertEqual(call(f"/runs/{run_id}/alerts")["total"], 1)
                self.assertEqual(call(f"/runs/{run_id}/frames?object_type=person&zone=main_gate")["total"], 3)
                evidence = call(f"/runs/{run_id}/alerts/0/evidence")
                self.assertEqual([f["frame_id"] for f in evidence["frames"]], ["s1", "s3"])
                prefix = call(f"/runs/{run_id}/results")["result"]
                self.assertEqual(prefix["alerts"], process(authored[:3], run_id=run_id)["alerts"])
                # A pause is client-side: no append request means no state change.
                self.assertEqual(call(f"/runs/{run_id}/results")["result"], prefix)
                duplicate = call(f"/streams/{run_id}/frames", "POST", feed[2])
                self.assertTrue(duplicate["duplicate"]); self.assertEqual(duplicate["new_alerts"], [])
                conflict = {**feed[2], "description": "conflict"}
                with self.assertRaises(HTTPError) as error:
                    call(f"/streams/{run_id}/frames", "POST", conflict)
                self.assertEqual(error.exception.code, 409); error.exception.close()
                out_of_order = {**feed[3], "timestamp_s": 1}
                with self.assertRaises(HTTPError) as error:
                    call(f"/streams/{run_id}/frames", "POST", out_of_order)
                self.assertEqual(error.exception.code, 422); error.exception.close()
                invalid = {**feed[3], "telemetry": {"battery_pct": 150}}
                with self.assertRaises(HTTPError) as error:
                    call(f"/streams/{run_id}/frames", "POST", invalid)
                self.assertEqual(error.exception.code, 422); error.exception.close()
                call(f"/streams/{run_id}/frames", "POST", feed[3])
                final = call(f"/runs/{run_id}/results")["result"]
                self.assertEqual(final, process(authored, run_id=run_id))
                self.assertEqual(call(f"/streams/{run_id}/complete", "POST")["status"], "completed")
                with self.assertRaises(HTTPError) as error:
                    call(f"/streams/{run_id}/frames", "POST", feed[3])
                self.assertEqual(error.exception.code, 409); error.exception.close()
                cancelled_id = call("/streams", "POST", {"scenario": "security"})["run_id"]
                self.assertEqual(call(f"/streams/{cancelled_id}/cancel", "POST")["status"], "cancelled")
                self.assertEqual(call(f"/runs/{cancelled_id}")["error"], "cancelled_by_user")
            finally:
                server.terminate(); server.wait(timeout=10)

    def test_interrupted_stream_is_not_resumed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "stream.db")
            owner = owner_from_token("stream-session-owner-123")
            first = Store(database_url="", sqlite_path=path)
            first.create_stream("interrupted_stream", owner, "security")
            first.append_stream("interrupted_stream", owner, load_scenario("security")[0])
            second = Store(database_url="", sqlite_path=path)
            run = second.get("interrupted_stream", owner)
            self.assertEqual((run["status"], run["error"]), ("failed", "interrupted_by_restart"))
            self.assertEqual(len(run["result"]["frames"]), 1)

    def test_bbox_prefix_matches_batch_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(database_url="", sqlite_path=os.path.join(temp, "bbox.db"))
            owner = owner_from_token("bbox-stream-session-123")
            store.create_stream("bbox_stream", owner, "custom")
            obs = Observation("person", "yard", "present", bbox=(.1, .2, .3, .6), confidence=.8)
            frames = (Frame("box1", 0, "first", {}, (obs,)), Frame("box2", 10, "second", {}, (obs,)))
            for frame in frames:
                store.append_stream("bbox_stream", owner, frame)
            self.assertEqual(store.get("bbox_stream", owner)["result"],
                             json.loads(json.dumps(process(frames, run_id="bbox_stream"))))


if __name__ == "__main__": unittest.main()
