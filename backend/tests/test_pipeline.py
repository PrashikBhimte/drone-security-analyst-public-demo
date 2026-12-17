import unittest

from app.domain.pipeline import process, query_frames
from app.ingest.scenarios import load_scenario


class PipelineTests(unittest.TestCase):
    def test_ordinary_pass_has_no_alert(self):
        result = process(load_scenario("ordinary"))
        self.assertEqual(result["alerts"], [])
        self.assertEqual([f["frame_id"] for f in query_frames(result, object_type="person")], ["o2", "o3"])

    def test_loiter_alert_cites_threshold_frames(self):
        result = process(load_scenario("security"))
        self.assertEqual(len(result["alerts"]), 1)
        self.assertEqual(result["alerts"][0]["evidence_frames"], ["s1", "s3"])

    def test_altitude_alert_deduplicates(self):
        result = process(load_scenario("safety"))
        self.assertEqual(len(result["alerts"]), 1)
        self.assertEqual(result["alerts"][0]["evidence_frames"], ["t2"])

    def test_replay_is_repeatable(self):
        frames = load_scenario("security")
        self.assertEqual(process(frames), process(frames))


if __name__ == "__main__":
    unittest.main()
