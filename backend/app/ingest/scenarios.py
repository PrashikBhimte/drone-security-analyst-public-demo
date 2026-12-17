import json
from pathlib import Path

from app.domain.models import Frame, Observation

SCENARIO_DIR = Path(__file__).resolve().parents[2] / "scenarios"
ALLOWED_OBJECTS = {"person", "car", "truck"}
ALLOWED_ZONES = {"main_gate", "driveway", "garage", "yard"}


def load_scenario(name: str) -> tuple[Frame, ...]:
    if not name.replace("_", "").isalnum():
        raise ValueError("Invalid scenario name")
    path = SCENARIO_DIR / f"{name}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    frames: list[Frame] = []
    seen: set[str] = set()
    previous = -1
    for raw in data["frames"]:
        frame_id = raw["frame_id"]
        timestamp = raw["timestamp_s"]
        if frame_id in seen or not isinstance(timestamp, int) or timestamp <= previous:
            raise ValueError(f"Duplicate ID or unordered timestamp at {frame_id}")
        seen.add(frame_id)
        previous = timestamp
        observations = tuple(Observation(**item) for item in raw["observations"])
        for item in observations:
            if item.object_type not in ALLOWED_OBJECTS or item.zone not in ALLOWED_ZONES:
                raise ValueError(f"Invalid observation at {frame_id}")
        frames.append(Frame(frame_id, timestamp, raw["description"], raw["telemetry"], observations))
    if not frames:
        raise ValueError("Scenario has no frames")
    return tuple(frames)
