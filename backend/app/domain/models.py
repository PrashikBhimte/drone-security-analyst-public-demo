from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class Observation:
    object_type: str
    zone: str
    activity: str
    entity_hint: str | None = None
    bbox: tuple[float, float, float, float] | None = None
    confidence: float | None = None


@dataclass(frozen=True)
class Frame:
    frame_id: str
    timestamp_s: int
    description: str
    telemetry: dict[str, Any]
    observations: tuple[Observation, ...]
    source: str = "simulated_text"
    image_path: str | None = None
    visibility: str = "unknown"


@dataclass(frozen=True)
class TraceStep:
    frame_id: str
    timestamp_s: int
    stage: str
    detail: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)
