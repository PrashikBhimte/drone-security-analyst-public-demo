"""Bounded local video sampling. Detection is deliberately a later adapter."""

import json
from pathlib import Path

import cv2

from app.domain.models import Frame

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = Path(__file__).resolve().parents[2] / "video_sources.json"
MAX_DURATION_S = 60
SAMPLE_INTERVAL_S = 1


def load_video_frames(source_name: str, *, save_frames: bool = False,
                      sample_interval_s: int = SAMPLE_INTERVAL_S) -> tuple[Frame, ...]:
    if not isinstance(sample_interval_s, int) or sample_interval_s < 1 or sample_interval_s > 10:
        raise ValueError("sample_interval_s must be an integer from 1 to 10")
    sources = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if source_name not in sources:
        raise ValueError(f"Unknown video source: {source_name}")
    source = sources[source_name]
    path = ROOT / "videos" / source["file"]
    if not path.is_file():
        raise FileNotFoundError(path)
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ValueError(f"Cannot decode video: {path.name}")
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        if fps <= 0 or count <= 0:
            raise ValueError("Video has invalid frame rate or length")
        duration = count / fps
        if duration > MAX_DURATION_S:
            raise ValueError(f"Video exceeds {MAX_DURATION_S} second limit")
        output_dir = ROOT / "videos" / "sampled" / source_name
        if save_frames:
            output_dir.mkdir(parents=True, exist_ok=True)
        frames: list[Frame] = []
        for second in range(0, int(duration), sample_interval_s):
            capture.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
            ok, image = capture.read()
            if not ok:
                raise ValueError(f"Decode failed at second {second}")
            image_path = None
            if save_frames:
                image_path = str(output_dir / f"{source_name}_{second:04d}.jpg")
                if not cv2.imwrite(image_path, image):
                    raise ValueError(f"Cannot save frame at second {second}")
            frames.append(Frame(
                frame_id=f"{source_name}_{second:04d}", timestamp_s=second,
                description="Video frame sampled; objects not yet detected",
                telemetry={**source["telemetry"], "video_offset_s": second},
                observations=(), source="video_sample", image_path=image_path,
            ))
        return tuple(frames)
    finally:
        capture.release()
