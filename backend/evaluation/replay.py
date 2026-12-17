"""Clearly labelled replay of locally precomputed detector output; no live inference."""

import argparse
import json
from pathlib import Path

from app.domain.models import Frame, Observation
from app.domain.pipeline import process
from app.ingest.video import ROOT


def replay(source: str) -> dict:
    path = ROOT / "videos" / "evaluation" / "predictions.json"
    predictions = json.loads(path.read_text(encoding="utf-8"))["yolox"]["predictions"]
    frames = []
    for row in predictions:
        fid = row["frame_id"]
        if not fid.startswith(source + "_"):
            continue
        second = int(fid.rsplit("_", 1)[1])
        observations = tuple(Observation(o["class"], o["zone"], "present",
                                         bbox=tuple(o["bbox"]), confidence=o["confidence"])
                             for o in row["observations"])
        frames.append(Frame(fid, second, "Preprocessed detector output", {"kind": "simulated",
                             "model_version": "opencv_zoo_yolox_s_2022nov"}, observations,
                            source="preprocessed_replay",
                            image_path=str(ROOT / "videos" / "evaluation" / f"{fid}.jpg")))
    if not frames:
        raise ValueError(f"No preprocessed frames for {source}")
    return process(tuple(frames))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", choices=["driveway_entry", "driveway_overview", "people_walk", "parked_car", "clear_car"])
    args = parser.parse_args()
    result = replay(args.source)
    print(json.dumps({"mode": "preprocessed_replay", "run_id": result["run_id"],
                      "frames": len(result["frames"]), "objects": [f["objects"] for f in result["frames"]],
                      "alerts": result["alerts"]}, indent=2))
