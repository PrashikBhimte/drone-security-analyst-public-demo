import unittest

from app.inference.zones import assign_zone
from app.ingest.video import load_video_frames


class VideoPerceptionTests(unittest.TestCase):
    def test_bottom_center_zone_assignment(self):
        zones = {"gate": [[.25, .5], [.75, .5], [.75, .9], [.25, .9]]}
        self.assertEqual(assign_zone((.4, .2, .6, .8), zones), "gate")
        self.assertEqual(assign_zone((.4, .0, .6, .3), zones), "unassigned")

    def test_invalid_sampling_rate(self):
        with self.assertRaisesRegex(ValueError, "sample_interval"):
            load_video_frames("driveway_entry", sample_interval_s=0)


if __name__ == "__main__":
    unittest.main()
