"""Independent fixture comparison; authored observations are shared by both agents."""

import json
import time
from collections import Counter
from pathlib import Path

from app.domain.models import Frame, Observation
from app.domain.pipeline import process, query_frames


def make_frames(case):
    return tuple(Frame(fid, second, case["name"], {},
                       (Observation(kind, zone, "present", hint),) if kind else ())
                 for fid, second, kind, zone, hint in case["frames"])


def stateless(frames):
    alerts = []
    visits = 0
    for frame in frames:
        for obs in frame.observations:
            visits += 1
            if obs.object_type == "person" and obs.zone == "main_gate":
                alerts.append({"rule_id": "gate_loiter", "timestamp_s": frame.timestamp_s})
            if obs.object_type == "person" and obs.zone == "garage":
                alerts.append({"rule_id": "restricted_intrusion", "timestamp_s": frame.timestamp_s})
    return {"alerts": alerts, "events": [], "visit_total": visits}


def fair_stateless(frames):
    """Only makes claims supported by a single frame; no duration or visit guesses."""
    alerts = []
    for frame in frames:
        for obs in frame.observations:
            if obs.object_type == "person" and obs.zone == "garage":
                alerts.append({"rule_id": "restricted_intrusion", "timestamp_s": frame.timestamp_s})
    return {"alerts": alerts, "events": [], "visit_total": 0}


def score(cases, agent):
    totals = dict(object_correct=0, object_total=0, event_correct=0, event_total=0,
                  event_false=0, event_missed=0,
                  visits_expected=0, visits_predicted=0, visits_absolute_error=0,
                  true_alerts=0, false_alerts=0, missed_alerts=0, duplicate_alerts=0,
                  premature_alerts=0,
                  alert_latencies_s=[])
    failures = []
    for case in cases:
        frames = make_frames(case)
        actual = agent(frames)
        predicted_objects = [(f.timestamp_s, o.object_type, o.zone) for f in frames for o in f.observations]
        truth_objects = [(second, kind, zone) for _, second, kind, zone, _ in case["frames"] if kind]
        totals["object_correct"] += sum(a == b for a, b in zip(predicted_objects, truth_objects))
        totals["object_total"] += len(truth_objects)
        observed_events = [(e["type"], e["timestamp_s"]) for e in actual["events"]]
        expected_events = [tuple(e) for e in case["events"]]
        matched_events = sum((Counter(observed_events) & Counter(expected_events)).values())
        totals["event_correct"] += matched_events
        totals["event_total"] += len(expected_events)
        totals["event_false"] += len(observed_events) - matched_events
        totals["event_missed"] += len(expected_events) - matched_events
        visits = actual["visit_total"] if "visit_total" in actual else sum(t["visit_count"] for t in actual["tracks"])
        totals["visits_expected"] += case["visits"]
        totals["visits_predicted"] += visits
        totals["visits_absolute_error"] += abs(visits - case["visits"])
        unmatched = list(actual["alerts"])
        for rule, trigger_s in case["alerts"]:
            candidates = [a for a in unmatched if a["rule_id"] == rule and a["timestamp_s"] >= trigger_s]
            if candidates:
                chosen = min(candidates, key=lambda a: a["timestamp_s"])
                unmatched.remove(chosen)
                totals["true_alerts"] += 1
                totals["alert_latencies_s"].append(chosen["timestamp_s"] - trigger_s)
            else:
                totals["missed_alerts"] += 1
                failures.append(f"{case['name']}: missed {rule} at {trigger_s}")
        for alert in unmatched:
            totals["false_alerts"] += 1
            for rule, trigger_s in case["alerts"]:
                if alert["rule_id"] == rule:
                    totals["premature_alerts" if alert["timestamp_s"] < trigger_s else "duplicate_alerts"] += 1
                    break
            failures.append(f"{case['name']}: unmatched {alert['rule_id']} at {alert['timestamp_s']}")
        if visits != case["visits"]:
            failures.append(f"{case['name']}: visits {visits}, expected {case['visits']}")
    return totals, failures


def benchmark():
    frames = tuple(Frame(f"perf_{i}", i, "empty", {}, ()) for i in range(5000))
    start = time.perf_counter()
    result = process(frames)
    ingest_s = time.perf_counter() - start
    start = time.perf_counter()
    for _ in range(100):
        query_frames(result, start_s=2000, end_s=2100)
    query_s = time.perf_counter() - start
    return {"frames": len(frames), "process_s": round(ingest_s, 4),
            "frames_per_s": round(len(frames) / ingest_s),
            "mean_query_ms": round(query_s * 10, 4),
            "note": "in-memory index, no disk or network"}


if __name__ == "__main__":
    cases = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
    baseline, baseline_failures = score(cases, stateless)
    fair, fair_failures = score(cases, fair_stateless)
    stateful, stateful_failures = score(cases, process)
    print(json.dumps({"cases": len(cases), "baseline": baseline, "baseline_failures": baseline_failures,
                      "fair_stateless": fair, "fair_stateless_failures": fair_failures,
                      "stateful": stateful, "stateful_failures": stateful_failures,
                      "benchmark": benchmark()}, indent=2))
