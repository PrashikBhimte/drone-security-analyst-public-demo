import unittest

from app.inference.zones import assign_zone
from app.ingest.video import load_video_frames
from app.ingest.preprocessed import load_replay, list_replays
from app.domain.pipeline import process


class VideoPerceptionTests(unittest.TestCase):
    def test_bottom_center_zone_assignment(self):
        zones = {"gate": [[.25, .5], [.75, .5], [.75, .9], [.25, .9]]}
        self.assertEqual(assign_zone((.4, .2, .6, .8), zones), "gate")
        self.assertEqual(assign_zone((.4, .0, .6, .3), zones), "unassigned")

    def test_invalid_sampling_rate(self):
        with self.assertRaisesRegex(ValueError, "sample_interval"):
            load_video_frames("driveway_entry", sample_interval_s=0)

    def test_packaged_replay_preserves_predictions_and_uncertainty(self):
        frames, package = load_replay("people_walk")
        self.assertEqual(len(frames), 14)
        self.assertEqual(sum(len(f.observations) for f in frames), 26)
        self.assertTrue(all(o.entity_hint is None for f in frames for o in f.observations))
        self.assertTrue(all(o.confidence is not None and o.bbox is not None for f in frames for o in f.observations))
        self.assertTrue(all(f.telemetry["kind"] == "simulated" for f in frames))
        self.assertEqual(package["zone_basis"], "image_space_demo")
        self.assertEqual(len(list_replays()), 1)
        result = process(frames, run_id="replay_test")
        self.assertEqual(result["alerts"], [])


if __name__ == "__main__":
    unittest.main()
