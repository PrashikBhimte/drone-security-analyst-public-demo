from dataclasses import replace
import unittest

from app.domain.models import Frame, Observation
from app.domain.pipeline import process


def f(fid, second, obs=(), visibility="unknown", **telemetry):
    return Frame(fid, second, fid, telemetry, tuple(obs), visibility=visibility)


class IntegrityTests(unittest.TestCase):
    def test_identical_duplicate_is_idempotent_and_run_id_stable(self):
        first = f("a", 0)
        one = process((first,))
        two = process((first, first))
        self.assertEqual(one, two)
        self.assertEqual(one["frames"][0]["evidence_ref"], f'{one["run_id"]}/a')

    def test_conflicting_duplicate_rejected(self):
        first = f("a", 0)
        with self.assertRaisesRegex(ValueError, "Conflicting duplicate"):
            process((first, replace(first, timestamp_s=1)))

    def test_out_of_order_rejected(self):
        with self.assertRaisesRegex(ValueError, "ordered"):
            process((f("a", 2), f("b", 1)))

    def test_invalid_timestamp_bbox_confidence_and_telemetry(self):
        bad = (f("a", -1), f("a", 0, [Observation("person", "yard", "present", bbox=(0.8, 0, 0.2, 1))]),
               f("a", 0, [Observation("person", "yard", "present", confidence=1.2)]),
               f("a", 0, battery_pct=101), f("a", 0, altitude_m=-1))
        for item in bad:
            with self.subTest(item=item), self.assertRaises(ValueError):
                process((item,))

    def test_missing_telemetry_does_not_raise_safety_alert(self):
        result = process((f("a", 0), f("b", 1, battery_pct=None)))
        self.assertEqual(result["alerts"], [])

    def test_missing_states_and_long_gap_reset_duration(self):
        obs = Observation("person", "main_gate", "present", "p")
        result = process((f("a", 0, [obs]), f("b", 30, visibility="occluded"),
                          f("c", 100, visibility="occluded"), f("d", 130, [obs])))
        self.assertEqual([e["type"] for e in result["events"]],
                         ["entered", "temporarily_missing", "lost_track", "reappeared"])
        self.assertEqual(result["tracks"][0]["visit_count"], 1)
        self.assertEqual(result["alerts"], [])
        self.assertEqual(result["events"][2]["evidence_status"], "inferred")

    def test_short_gap_can_support_inferred_loitering(self):
        obs = Observation("person", "main_gate", "present", "p")
        result = process((f("a", 0, [obs]), f("b", 60, [obs]),
                          f("c", 90, visibility="occluded"), f("d", 120, [obs])))
        self.assertEqual(result["alerts"][0]["rule_id"], "gate_loiter")
        self.assertEqual(result["alerts"][0]["evidence_status"], "inferred")

    def test_uncertain_reappearance_never_claims_return(self):
        box = (0.1, 0.1, 0.3, 0.5)
        obs = Observation("person", "yard", "present", bbox=box, confidence=0.7)
        result = process((f("a", 0, [obs]), f("b", 100), f("c", 150, [obs])))
        self.assertFalse(any(e["type"] == "returned" for e in result["events"]))
        self.assertFalse(any(t["visit_count"] > 1 for t in result["tracks"]))

    def test_overlapping_detections_do_not_confirm_identity(self):
        first = Observation("person", "yard", "present", bbox=(0.1, 0.1, 0.3, 0.5))
        second = Observation("person", "yard", "present", bbox=(0.15, 0.1, 0.35, 0.5))
        result = process((f("a", 0, [first, second]), f("b", 10, [first, second])))
        self.assertEqual(len(result["tracks"]), 2)
        self.assertTrue(all(not t["identity_certain"] for t in result["tracks"]))


if __name__ == "__main__":
    unittest.main()
