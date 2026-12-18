import unittest

from app.domain.models import Frame, Observation
from app.domain.pipeline import Rules, process


def frame(name, second, observations=(), **telemetry):
    return Frame(name, second, name, telemetry, tuple(observations))


def person(zone="main_gate", hint="p1", bbox=None):
    return Observation("person", zone, "present", hint, bbox)


class ContextTests(unittest.TestCase):
    def test_brief_visit_is_normal_and_repeated_sightings_are_one_visit(self):
        result = process((frame("a", 0, [person()]), frame("b", 30, [person()]),
                          frame("c", 60, [person("yard")]), frame("d", 120)))
        self.assertEqual(result["alerts"], [])
        self.assertEqual(result["tracks"][0]["visit_count"], 1)

    def test_repeated_visit_requires_positive_exit_and_certain_identity(self):
        result = process((frame("a", 0, [person()]), frame("b", 10, [person()]),
                          frame("c", 20, [Observation("person", "main_gate", "exited_property", "p1")]),
                          frame("d", 120, [person()])))
        self.assertEqual(result["tracks"][0]["visit_count"], 2)
        self.assertEqual([e["type"] for e in result["events"] if e["type"] == "returned"], ["returned"])

    def test_confirmed_exit_after_midnight_keeps_cumulative_visits(self):
        # Held-out sequence: positive exit before midnight, re-entry next day after the return window.
        vehicle = lambda activity: Observation("car", "driveway", activity, "car_midnight")
        result = process((frame("h1", 86340, [vehicle("present")]),
                          frame("h2", 86350, [vehicle("exited_property")]),
                          frame("h3", 90100, [vehicle("present")]),
                          frame("h4", 90110, [vehicle("present")])))
        self.assertEqual(result["tracks"][0]["visit_count"], 2)
        self.assertEqual([(e["type"], e["timestamp_s"]) for e in result["events"]],
                         [("entered", 86340), ("confirmed_exit", 86350), ("entered", 90100)])
        self.assertEqual(result["alerts"], [])

    def test_confirmed_exit_short_return_emits_return_once(self):
        vehicle = lambda activity: Observation("car", "driveway", activity, "car_short")
        result = process((frame("r1", 0, [vehicle("present")]),
                          frame("r2", 10, [vehicle("exited_property")]),
                          frame("r3", 100, [vehicle("present")]),
                          frame("r4", 110, [vehicle("present")])))
        self.assertEqual(result["tracks"][0]["visit_count"], 2)
        self.assertEqual([e["type"] for e in result["events"]].count("returned"), 1)

    def test_missing_observation_within_grace_does_not_create_visit(self):
        result = process((frame("a", 0, [person()]), frame("b", 20), frame("c", 40, [person()])))
        self.assertEqual(result["tracks"][0]["visit_count"], 1)
        self.assertFalse(any(e["type"] == "exited" for e in result["events"]))

    def test_loiter_across_midnight_deduplicates(self):
        result = process((frame("a", 86340, [person()]), frame("b", 86400, [person()]),
                          frame("c", 86460, [person()]), frame("d", 86520, [person()])))
        self.assertEqual([a["rule_id"] for a in result["alerts"]], ["gate_loiter"])
        self.assertEqual(result["alerts"][0]["evidence_frames"], ["a", "c"])

    def test_restricted_zone_intrusion_once_per_ongoing_incident(self):
        result = process((frame("a", 0, [person("garage")]), frame("b", 10, [person("garage")]),
                          frame("c", 20, [person("garage")])))
        self.assertEqual([a["rule_id"] for a in result["alerts"]], ["restricted_intrusion"])
        self.assertEqual(result["alerts"][0]["severity"], "critical")
        self.assertTrue(result["alerts"][0]["recommended_action"])

    def test_duplicate_frame_does_not_extend_duration(self):
        first = frame("a", 0, [person()])
        result = process((first, first, frame("b", 60, [person()])))
        self.assertEqual(len(result["frames"]), 2)
        self.assertEqual(result["alerts"], [])

    def test_low_battery_alert_reopens_after_recovery(self):
        result = process((frame("a", 0, battery_pct=19), frame("b", 10, battery_pct=18),
                          frame("c", 20, battery_pct=30), frame("d", 30, battery_pct=15)))
        self.assertEqual([a["evidence_frames"] for a in result["alerts"]], [["a"], ["d"]])

    def test_uncertain_identity_is_not_claimed_as_return(self):
        box = (0.1, 0.1, 0.3, 0.5)
        result = process((frame("a", 0, [person(hint=None, bbox=box)]),
                          frame("b", 20, [person(hint=None, bbox=box)]),
                          frame("c", 80), frame("d", 120, [person(hint=None, bbox=box)])))
        self.assertFalse(any(e["type"] == "returned" for e in result["events"]))
        self.assertFalse(result["tracks"][0]["identity_certain"])

    def test_configurable_threshold(self):
        result = process((frame("a", 0, [person()]), frame("b", 30, [person()])),
                         Rules(loiter_seconds=30))
        self.assertEqual(result["alerts"][0]["rule_id"], "gate_loiter")

    def test_gap_without_intermediate_frame_does_not_prove_new_visit(self):
        result = process((frame("a", 0, [person()]), frame("b", 100, [person()])))
        self.assertEqual(result["tracks"][0]["visit_count"], 1)
        self.assertEqual([e["type"] for e in result["events"]],
                         ["entered", "lost_track", "reappeared"])

    def test_box_association_is_uncertain(self):
        box = (0.1, 0.1, 0.3, 0.5)
        result = process((frame("a", 0, [person(hint=None, bbox=box)]),
                          frame("b", 10, [person(hint=None, bbox=box)])))
        self.assertEqual(len(result["tracks"]), 1)
        self.assertEqual(result["tracks"][0]["visit_count"], 1)
        self.assertFalse(result["tracks"][0]["identity_certain"])


if __name__ == "__main__":
    unittest.main()
