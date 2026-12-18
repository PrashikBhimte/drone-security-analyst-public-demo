"""Deterministic context memory; timestamps are monotonic seconds across midnight."""

from dataclasses import asdict, dataclass, field
import hashlib
import json
import math

from app.domain.models import Frame, TraceStep


@dataclass(frozen=True)
class Rules:
    version: str = "v2"
    loiter_seconds: int = 120
    missing_grace_seconds: int = 75
    revisit_window_seconds: int = 3600
    max_altitude_m: float = 60
    low_battery_pct: float = 20
    restricted_zones: frozenset[str] = frozenset({"garage"})
    loiter_zones: frozenset[str] = frozenset({"main_gate"})


@dataclass
class Track:
    key: str
    object_type: str
    identity_certain: bool
    zone: str
    first_s: int
    last_s: int
    first_frame: str
    last_frame: str
    zone_start_s: int
    zone_first_frame: str
    visit_count: int = 1
    active: bool = True
    incident_keys: set[str] = field(default_factory=set)
    state: str = "observed"
    exit_confirmed: bool = False
    gap_start_s: int | None = None


def _iou(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    intersection = max(0, x2 - x1) * max(0, y2 - y1)
    aa = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    bb = max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    return intersection / (aa + bb - intersection) if aa + bb > intersection else 0.0


def _validate_frame(frame: Frame) -> None:
    if not frame.frame_id or not isinstance(frame.timestamp_s, int) or isinstance(frame.timestamp_s, bool) or frame.timestamp_s < 0:
        raise ValueError("Frame ID and nonnegative integer timestamp are required")
    if frame.visibility not in {"clear", "occluded", "unknown"}:
        raise ValueError(f"Invalid visibility at {frame.frame_id}")
    if not isinstance(frame.telemetry, dict):
        raise ValueError(f"Invalid telemetry at {frame.frame_id}")
    for key, low, high in (("altitude_m", 0, 10000), ("battery_pct", 0, 100)):
        value = frame.telemetry.get(key)
        if value is not None and (not isinstance(value, (int, float)) or isinstance(value, bool)
                                  or not math.isfinite(value) or not low <= value <= high):
            raise ValueError(f"Invalid {key} at {frame.frame_id}")
    for obs in frame.observations:
        if obs.confidence is not None and (not isinstance(obs.confidence, (int, float))
                                           or not math.isfinite(obs.confidence) or not 0 <= obs.confidence <= 1):
            raise ValueError(f"Invalid confidence at {frame.frame_id}")
        if obs.bbox is not None:
            box = obs.bbox
            if (len(box) != 4 or any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in box)
                    or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1)):
                raise ValueError(f"Invalid bounding box at {frame.frame_id}")


def process(frames: tuple[Frame, ...], rules: Rules = Rules(), *, run_id: str | None = None) -> dict:
    # Validate the whole run before emitting partial results.
    unique: dict[str, Frame] = {}
    prior_time = -1
    for frame in frames:
        _validate_frame(frame)
        if frame.frame_id in unique:
            if frame != unique[frame.frame_id]:
                raise ValueError(f"Conflicting duplicate frame: {frame.frame_id}")
            continue
        if frame.timestamp_s < prior_time:
            raise ValueError("Frames must be ordered by monotonic timestamp")
        unique[frame.frame_id] = frame
        prior_time = frame.timestamp_s
    if run_id is None:
        payload = json.dumps({"frames": [asdict(frame) for frame in unique.values()],
                              "rules": asdict(rules)}, sort_keys=True, default=str).encode()
        run_id = hashlib.sha256(payload).hexdigest()[:16]
    if not run_id or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in run_id):
        raise ValueError("Invalid run ID")
    trace: list[TraceStep] = []
    alerts: list[dict] = []
    events: list[dict] = []
    index: list[dict] = []
    tracks: dict[str, Track] = {}
    boxes: dict[str, tuple[float, float, float, float]] = {}
    safety_open: set[str] = set()
    seen_frames: dict[str, Frame] = {}
    previous_time = -1
    anonymous_counter = 0

    def event(kind: str, track: Track, frame: Frame, evidence: list[str]) -> None:
        events.append({"type": kind, "entity": track.key, "zone": track.zone,
                       "visit_no": track.visit_count, "timestamp_s": frame.timestamp_s,
                       "evidence_frames": evidence,
                       "evidence_refs": [f"{run_id}/{fid}" for fid in evidence],
                       "evidence_status": "inferred" if kind == "lost_track" else "uncertain" if kind in {"temporarily_missing", "reappeared"} else "confirmed",
                       "identity_certain": track.identity_certain})

    def alert(rule_id: str, severity: str, frame: Frame, evidence: list[str],
              condition: str, action: str, status: str = "confirmed") -> None:
        alerts.append({"rule_id": rule_id, "rule_version": rules.version,
                       "severity": severity, "timestamp_s": frame.timestamp_s,
                       "triggering_condition": condition, "recommended_action": action,
                       "evidence_frames": list(dict.fromkeys(evidence)),
                       "evidence_refs": [f"{run_id}/{fid}" for fid in dict.fromkeys(evidence)],
                       "evidence_status": status})
        trace.append(TraceStep(frame.frame_id, frame.timestamp_s, "alerted", {"rule_id": rule_id}))

    for frame in frames:
        if frame.frame_id in seen_frames:
            if frame == seen_frames[frame.frame_id]:
                continue
            raise ValueError(f"Conflicting duplicate frame: {frame.frame_id}")
        if frame.timestamp_s < previous_time:
            raise ValueError("Frames must be ordered by monotonic timestamp")
        seen_frames[frame.frame_id] = frame
        previous_time = frame.timestamp_s
        trace.append(TraceStep(frame.frame_id, frame.timestamp_s, "received", {"source": frame.source}))
        trace.append(TraceStep(frame.frame_id, frame.timestamp_s, "normalized", {"telemetry": frame.telemetry,
                                                                                  "description": frame.description}))
        trace.append(TraceStep(frame.frame_id, frame.timestamp_s, "observed",
                               {"objects": [asdict(o) for o in frame.observations]}))
        index.append({"frame_id": frame.frame_id, "timestamp_s": frame.timestamp_s,
                      "evidence_ref": f"{run_id}/{frame.frame_id}", "visibility": frame.visibility,
                      "telemetry_status": "missing" if not frame.telemetry else "simulated" if frame.telemetry.get("kind") == "simulated" else "provided",
                      "description": frame.description, "source": frame.source,
                      "image_path": frame.image_path,
                      "objects": sorted({o.object_type for o in frame.observations})})
        for track in tracks.values():
            if track.active and frame.timestamp_s - track.last_s > rules.missing_grace_seconds:
                track.active = False
                track.state = "lost_track"
                track.gap_start_s = track.last_s
                event("lost_track", track, frame, [track.last_frame, frame.frame_id])
        matched: set[str] = set()
        for obs in frame.observations:
            key = obs.entity_hint if obs.entity_hint and (obs.confidence is None or obs.confidence >= 0.5) else None
            if key is None and obs.bbox:
                candidates = [(candidate, _iou(obs.bbox, box)) for candidate, box in boxes.items()
                              if candidate not in matched and tracks[candidate].active
                              and tracks[candidate].object_type == obs.object_type
                              and frame.timestamp_s - tracks[candidate].last_s <= rules.missing_grace_seconds]
                if candidates:
                    best, score = max(candidates, key=lambda pair: pair[1])
                    if score >= 0.3:
                        key = best
            if key is None:
                anonymous_counter += 1
                key = f"uncertain_{anonymous_counter}"
            if key in matched:
                continue
            matched.add(key)
            track = tracks.get(key)
            if track and track.object_type != obs.object_type:
                raise ValueError(f"Entity {key} changed object class")
            if track is None:
                track = Track(key, obs.object_type, key == obs.entity_hint,
                              obs.zone, frame.timestamp_s, frame.timestamp_s,
                              frame.frame_id, frame.frame_id, frame.timestamp_s, frame.frame_id)
                tracks[key] = track
                event("entered", track, frame, [frame.frame_id])
            elif not track.active:
                recent_return = False
                if track.exit_confirmed:
                    # The return window controls the "returned" event, not the run's cumulative visit count.
                    recent_return = frame.timestamp_s - track.last_s <= rules.revisit_window_seconds
                    track.visit_count += 1
                track.active = True
                track.state = "observed"
                track.zone, track.zone_start_s, track.zone_first_frame = obs.zone, frame.timestamp_s, frame.frame_id
                track.incident_keys.clear()
                track.gap_start_s = None
                event("entered" if track.exit_confirmed else "reappeared", track, frame, [track.last_frame, frame.frame_id])
                if track.exit_confirmed and recent_return and track.identity_certain:
                    event("returned", track, frame, [track.first_frame, frame.frame_id])
                track.exit_confirmed = False
            elif track.zone != obs.zone:
                event("exited_zone", track, frame, [track.last_frame, frame.frame_id])
                track.zone, track.zone_start_s, track.zone_first_frame = obs.zone, frame.timestamp_s, frame.frame_id
                track.incident_keys.clear()
                track.gap_start_s = None
                event("entered", track, frame, [frame.frame_id])
            elif track.state == "temporarily_missing":
                track.state = "observed"
                event("reappeared", track, frame, [track.last_frame, frame.frame_id])
            track.last_s, track.last_frame = frame.timestamp_s, frame.frame_id
            track.state = "observed"
            if obs.bbox:
                boxes[key] = obs.bbox
            duration = frame.timestamp_s - track.zone_start_s
            trace.append(TraceStep(frame.frame_id, frame.timestamp_s, "tracked",
                                   {"entity": key, "zone": obs.zone, "duration_s": duration,
                                    "visit_no": track.visit_count, "identity_certain": track.identity_certain}))
            if obs.object_type == "person" and obs.zone in rules.restricted_zones and "intrusion" not in track.incident_keys:
                track.incident_keys.add("intrusion")
                alert("restricted_intrusion", "critical", frame, [frame.frame_id],
                      f"Person observed in restricted zone {obs.zone}",
                      "Verify the scene and contact onsite security if unauthorized.",
                      "confirmed" if frame.source == "simulated_text" else "uncertain")
            if (obs.object_type == "person" and obs.zone in rules.loiter_zones
                    and duration >= rules.loiter_seconds and "loiter" not in track.incident_keys):
                track.incident_keys.add("loiter")
                alert("gate_loiter", "warning", frame, [track.zone_first_frame, frame.frame_id],
                      f"Person present in {obs.zone} for at least {rules.loiter_seconds} seconds",
                      "Review the cited frames and check the gate with onsite staff.",
                      "inferred" if track.gap_start_s is not None else "confirmed" if frame.source == "simulated_text" else "uncertain")
            if obs.activity == "exited_property":
                track.active = False
                track.state = "confirmed_exit"
                track.exit_confirmed = True
                event("confirmed_exit", track, frame, [frame.frame_id])
        for key, track in tracks.items():
            if track.active and key not in matched and track.state != "temporarily_missing":
                track.state = "temporarily_missing"
                track.gap_start_s = frame.timestamp_s
                event("temporarily_missing", track, frame, [track.last_frame, frame.frame_id])
        checks = (("altitude_limit", frame.telemetry.get("altitude_m"), rules.max_altitude_m, ">",
                   "Reduce altitude and verify flight safety."),
                  ("low_battery", frame.telemetry.get("battery_pct"), rules.low_battery_pct, "<=",
                   "Return the drone to its dock or land safely."))
        for rule_id, value, limit, operator, action in checks:
            triggered = (isinstance(value, (int, float)) and not isinstance(value, bool)
                         and (value > limit if operator == ">" else value <= limit))
            if triggered and rule_id not in safety_open:
                safety_open.add(rule_id)
                alert(rule_id, "critical", frame, [frame.frame_id],
                      f"{rule_id}: {value} {operator} {limit}", action,
                      "inferred" if frame.telemetry.get("kind") == "simulated" else "confirmed")
            elif not triggered and value is not None:
                safety_open.discard(rule_id)
        trace.append(TraceStep(frame.frame_id, frame.timestamp_s, "indexed", {"frame_id": frame.frame_id}))
    return {"run_id": run_id, "frames": index, "events": events, "alerts": alerts,
            "tracks": [dict(key=t.key, object_type=t.object_type, identity_certain=t.identity_certain,
                            visit_count=t.visit_count, active=t.active, state=t.state,
                            last_frame=t.last_frame) for t in tracks.values()],
            "trace": [step.as_dict() for step in trace]}


def query_frames(result: dict, *, object_type: str | None = None,
                 start_s: int | None = None, end_s: int | None = None) -> list[dict]:
    return [frame for frame in result["frames"]
            if (object_type is None or object_type in frame["objects"])
            and (start_s is None or frame["timestamp_s"] >= start_s)
            and (end_s is None or frame["timestamp_s"] <= end_s)]
