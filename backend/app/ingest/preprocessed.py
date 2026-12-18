"""Trusted, packaged detector replay. No runtime model or source video required."""

import json
from pathlib import Path

from app.domain.models import Frame, Observation

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "preprocessed"
AVAILABLE = {"people_walk"}


def list_replays():
    items = []
    for name in sorted(AVAILABLE):
        path = PACKAGE_DIR / f"{name}.json"
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            items.append({key: data[key] for key in ("name", "source_url", "license_url", "creator",
                                                  "model_version", "sampling_interval_s", "zone_basis", "telemetry_provenance")})
    return items


def load_replay(name: str):
    if name not in AVAILABLE:
        raise FileNotFoundError("Replay unavailable")
    data = json.loads((PACKAGE_DIR / f"{name}.json").read_text(encoding="utf-8"))
    frames = tuple(Frame(frame_id=row["frame_id"], timestamp_s=row["timestamp_s"],
                         description=row["description"], telemetry=row["telemetry"],
                         observations=tuple(Observation(**o) for o in row["observations"]),
                         source="preprocessed_video_detection", image_path=row["image_url"],
                         visibility=row["visibility"]) for row in data["frames"])
    return frames, data
