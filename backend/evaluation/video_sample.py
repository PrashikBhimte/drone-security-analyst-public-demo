"""Create a fixed 30-frame contact sheet and independent annotation template."""

import json
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SOURCES = json.loads((ROOT / "backend" / "video_sources.json").read_text())
NAMES = ("driveway_entry", "driveway_overview", "people_walk", "parked_car", "clear_car")


def make_sample():
    output = ROOT / "videos" / "evaluation"
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    annotations = []
    for name in NAMES:
        cap = cv2.VideoCapture(str(ROOT / "videos" / SOURCES[name]["file"]))
        if not cap.isOpened():
            raise ValueError(f"Cannot open {name}")
        duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / cap.get(cv2.CAP_PROP_FPS)
        row = []
        for slot in range(6):
            second = round((duration - 1) * slot / 5)
            cap.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
            ok, image = cap.read()
            if not ok:
                raise ValueError(f"Cannot sample {name} at {second}s")
            frame_id = f"{name}_{second:04d}"
            path = output / f"{frame_id}.jpg"
            cv2.imwrite(str(path), image)
            thumb = cv2.resize(image, (480, 270))
            cv2.putText(thumb, frame_id, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, .6, (0, 0, 0), 3)
            cv2.putText(thumb, frame_id, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 1)
            row.append(thumb)
            annotations.append({"frame_id": frame_id, "image": str(path), "person": None,
                                "vehicle": None, "note": "Set each label true or false after inspection"})
        rows.append(np.hstack(row))
        cap.release()
    cv2.imwrite(str(output / "contact_sheet.jpg"), np.vstack(rows))
    template = Path(__file__).parent / "video_ground_truth.json"
    if not template.exists():
        template.write_text(json.dumps([{k: row[k] for k in ("frame_id", "person", "vehicle", "note")}
                                        for row in annotations], indent=2), encoding="utf-8")
    print(template)


if __name__ == "__main__":
    make_sample()
