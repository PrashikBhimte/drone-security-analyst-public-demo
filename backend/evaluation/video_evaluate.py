"""Frame-class presence evaluation; manual labels never depend on predictions."""

import json
import statistics
import time
from pathlib import Path

import cv2

from app.domain.models import Frame
from app.inference.detector import HogPersonDetector, YoloXDetector
from app.ingest.video import ROOT, MANIFEST

EVAL = ROOT / "videos" / "evaluation"
MODEL = ROOT / "models" / "yolox_s_opencv.onnx"
VEHICLES = {"car", "truck", "bus", "motorcycle"}


def evaluate():
    labels = json.loads((Path(__file__).parent / "video_ground_truth.json").read_text(encoding="utf-8"))
    if len(labels) != 30 or any(row["person"] not in {True, False, None}
                                or row["vehicle"] not in {True, False, None} for row in labels):
        raise ValueError("Complete the 30-frame manual ground truth first")
    sources = json.loads(MANIFEST.read_text(encoding="utf-8"))
    results = {}
    for name in ("hog", "yolox"):
        start = time.perf_counter()
        detector = HogPersonDetector() if name == "hog" else YoloXDetector(MODEL)
        load_s = time.perf_counter() - start
        timings = []
        predictions = []
        counts = {group: {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "excluded": 0}
                  for group in ("person", "vehicle")}
        for row in labels:
            frame_id = row["frame_id"]
            source_name = next(s for s in sources if frame_id.startswith(s + "_"))
            detector.zones = sources[source_name].get("zones", {}) if name == "yolox" else {}
            image_path = str(EVAL / f"{frame_id}.jpg")
            frame = Frame(frame_id, int(frame_id.rsplit("_", 1)[1]), "sample", {}, (),
                          image_path=image_path)
            start = time.perf_counter()
            output = detector.detect(frame)
            timings.append(time.perf_counter() - start)
            pred = {"person": any(o.object_type == "person" for o in output.observations),
                    "vehicle": any(o.object_type in VEHICLES for o in output.observations)}
            for group in counts:
                truth = row[group]
                if truth is None:
                    counts[group]["excluded"] += 1
                else:
                    key = "tp" if truth and pred[group] else "fn" if truth else "fp" if pred[group] else "tn"
                    counts[group][key] += 1
            predictions.append({"frame_id": frame_id, "labels": pred,
                                "observations": [{"class": o.object_type, "confidence": o.confidence,
                                                  "bbox": o.bbox, "zone": o.zone} for o in output.observations]})
            if name == "yolox" and frame_id in {"driveway_entry_0000", "driveway_overview_0000",
                                                 "people_walk_0003", "parked_car_0000", "clear_car_0006"}:
                image = cv2.imread(image_path)
                h, w = image.shape[:2]
                for obs in output.observations:
                    x1, y1, x2, y2 = obs.bbox
                    cv2.rectangle(image, (int(x1*w), int(y1*h)), (int(x2*w), int(y2*h)), (0, 255, 0), 3)
                    cv2.putText(image, f"{obs.object_type} {obs.confidence:.2f} {obs.zone}",
                                (int(x1*w), max(20, int(y1*h)-8)), cv2.FONT_HERSHEY_SIMPLEX,
                                .7, (0, 255, 0), 2)
                cv2.imwrite(str(EVAL / f"annotated_{frame_id}.jpg"), image)
        for group, c in counts.items():
            c["precision"] = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else None
            c["recall"] = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else None
        results[name] = {"load_s": round(load_s, 3), "mean_frame_s": round(statistics.mean(timings), 3),
                         "median_frame_s": round(statistics.median(timings), 3),
                         "counts": counts, "predictions": predictions}
    (EVAL / "predictions.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "predictions"}
                      for k, v in results.items()}, indent=2))


if __name__ == "__main__":
    evaluate()
