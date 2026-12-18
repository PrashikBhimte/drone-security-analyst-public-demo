import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ApiTests(unittest.TestCase):
    def test_http_persistence_replay_and_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            probe = socket.socket()
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
            probe.close()
            env = {**os.environ, "LOCAL_DB_PATH": os.path.join(temp, "test.db")}
            # Explicit empty value prevents backend/.env from redirecting this test to Supabase.
            env["DATABASE_URL"] = ""
            server = subprocess.Popen([os.sys.executable, "-m", "uvicorn", "app.api.main:app",
                                       "--host", "127.0.0.1", "--port", str(port), "--log-level", "error"],
                                      env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            base = f"http://127.0.0.1:{port}"

            def call(path, method="GET", token="session-one-secret-123", payload=None):
                body = json.dumps(payload).encode() if payload is not None else None
                request = Request(base + path, data=body, method=method,
                                  headers={"X-Session-Token": token, "Content-Type": "application/json"})
                with urlopen(request, timeout=15) as response:
                    return json.load(response)

            try:
                for _ in range(50):
                    try:
                        self.assertEqual(call("/ready")["status"], "ready")
                        break
                    except URLError:
                        time.sleep(.1)
                else:
                    self.fail("API did not start")
                first = call("/runs/scenario/security", "POST")
                self.assertEqual(first["status"], "completed")
                self.assertFalse(first["replayed"])
                run_id = first["run_id"]
                self.assertTrue(call("/runs/scenario/security", "POST")["replayed"])
                self.assertEqual(call(f"/runs/{run_id}/frames?object_type=person&zone=main_gate")["total"], 3)
                self.assertEqual(call(f"/runs/{run_id}/frames?evidence_ref={run_id}/s3")["total"], 1)
                self.assertEqual(call(f"/runs/{run_id}/alerts")["total"], 1)
                evidence = call(f"/runs/{run_id}/alerts/0/evidence")
                self.assertEqual({f["evidence_ref"] for f in evidence["frames"]},
                                 set(evidence["alert"]["evidence_refs"]))
                self.assertEqual(call(f"/runs/{run_id}/summary")["frames"], 4)
                self.assertEqual(call("/evaluation")["scenario_cases"], 7)
                self.assertIn("guided_demo", call("/scenarios")["items"])
                self.assertIn("items", call("/videos"))
                self.assertEqual(call("/replays")["items"][0]["name"], "people_walk")
                replay_id = call("/runs/replay/people_walk", "POST")["run_id"]
                replay = call(f"/runs/{replay_id}/results")["result"]
                self.assertEqual(len(replay["frames"]), 14)
                self.assertEqual(replay["alerts"], [])
                replay_frame = call(f"/runs/{replay_id}/frames/people_walk_0000")
                self.assertTrue(replay_frame["image_url"].startswith("/replay/people_walk/"))
                frame = call(f"/runs/{run_id}/frames/s3")
                self.assertEqual(frame["observations"][0]["object_type"], "person")
                self.assertEqual(frame["telemetry"]["location"], "main_gate")
                with self.assertRaises(HTTPError) as no_image:
                    call(f"/runs/{run_id}/frames/s3/image")
                self.assertEqual(no_image.exception.code, 404)
                no_image.exception.close()
                self.assertGreater(call(f"/runs/{run_id}/events")["total"], 0)
                self.assertEqual(call(f"/runs/{run_id}/entities")["total"], 1)
                guided_id = call("/runs/scenario/guided_demo", "POST")["run_id"]
                guided = call(f"/runs/{guided_id}/results")["result"]
                self.assertEqual(next(t["visit_count"] for t in guided["tracks"] if t["key"] == "vehicle_demo"), 2)
                self.assertEqual(guided["alerts"][0]["rule_id"], "gate_loiter")
                analyst_summary = call(f"/runs/{guided_id}/analyst/summary")
                self.assertIn("6 frames", analyst_summary["answer"])
                analyst = call(f"/runs/{guided_id}/analyst/ask", "POST", payload={"question": "Why the alert?"})
                self.assertEqual(analyst["mode"], "deterministic_fallback")
                self.assertIn("frame:d6", analyst["citations"])
                with self.assertRaises(HTTPError) as hidden_analyst:
                    call(f"/runs/{guided_id}/analyst/summary", token="another-session-secret-456")
                self.assertEqual(hidden_analyst.exception.code, 404)
                hidden_analyst.exception.close()
                custom = {"frames": [{"frame_id": "c1", "timestamp_s": 0,
                                      "telemetry": {"battery_pct": 5}, "observations": []}]}
                custom_id = call("/runs/custom", "POST", payload=custom)["run_id"]
                self.assertEqual(call(f"/runs/{custom_id}/alerts")["items"][0]["rule_id"], "low_battery")
                with self.assertRaises(HTTPError) as invalid:
                    call("/runs/custom", "POST", payload={"frames": [{"frame_id": "bad", "timestamp_s": 0,
                           "telemetry": {"battery_pct": 150}, "observations": []}]})
                self.assertEqual(invalid.exception.code, 422)
                failed_id = json.load(invalid.exception)["detail"]["run_id"]
                invalid.exception.close()
                self.assertEqual(call(f"/runs/{failed_id}")["status"], "failed")
                with self.assertRaises(HTTPError) as hidden:
                    call(f"/runs/{run_id}", token="another-session-secret-456")
                self.assertEqual(hidden.exception.code, 404)
                hidden.exception.close()
            finally:
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
