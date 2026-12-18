"""Reproducible tuning-set comparison; labels remain independent of predictions."""

import json
import statistics
import tempfile
import time
from pathlib import Path

import cv2

from app.domain.models import Frame
from app.inference.detector import YoloXDetector
from evaluation.video_evaluate import EVAL, MODEL, VEHICLES

LABELS = json.loads((Path(__file__).parent / "video_ground_truth.json").read_text())
OVERHEAD = {"driveway_entry", "driveway_overview", "parked_car"}


def source(frame_id):
    return frame_id.rsplit("_", 1)[0]


def tile_detect(detector, frame, scratch):
    image = cv2.imread(frame.image_path)
    height, width = image.shape[:2]
    # Two tiles per axis, 20% overlap relative to each tile's dimension.
    tw, th = round(width / 1.8), round(height / 1.8)
    candidates = []
    for y in (0, height - th):
        for x in (0, width - tw):
            path = scratch / f"{frame.frame_id}_{x}_{y}.jpg"
            cv2.imwrite(str(path), image[y:y + th, x:x + tw])
            crop = Frame(frame.frame_id, frame.timestamp_s, frame.source, frame.telemetry, (), image_path=str(path))
            for obs in detector.detect(crop).observations:
                a, b, c, d = obs.bbox
                box = ((x + a * tw) / width, (y + b * th) / height,
                       (x + c * tw) / width, (y + d * th) / height)
                candidates.append((obs.object_type, obs.confidence, box))
            path.unlink()
    if not candidates:
        return [], 0
    # Class-aware NMS at IoU 0.5. Highest-scoring retained prediction keeps its score.
    boxes = [[a, b, c - a, d - b] for _, _, (a, b, c, d) in candidates]
    classes = {kind: i for i, kind in enumerate(sorted({c[0] for c in candidates}))}
    keep = cv2.dnn.NMSBoxesBatched(boxes, [c[1] for c in candidates],
                                   [classes[c[0]] for c in candidates], detector.confidence, 0.5)
    return [candidates[int(i)] for i in keep], len(candidates) - len(keep)


def evaluate_config(name, size, threshold, tiled=False):
    start = time.perf_counter()
    detector = YoloXDetector(MODEL, confidence=threshold, input_size=size)
    load_s = time.perf_counter() - start
    counts = {group: {k: 0 for k in ("tp", "fp", "fn", "tn", "excluded")}
              for group in ("person", "vehicle")}
    timings, predictions, duplicates = [], [], 0
    with tempfile.TemporaryDirectory(dir=EVAL) as temp:
        scratch = Path(temp)
        for row in LABELS:
            fid = row["frame_id"]
            frame = Frame(fid, int(fid.rsplit("_", 1)[1]), "sample", {}, (),
                          image_path=str(EVAL / f"{fid}.jpg"))
            start = time.perf_counter()
            if tiled:
                found, removed = tile_detect(detector, frame, scratch)
                duplicates += removed
            else:
                output = detector.detect(frame)
                found = [(o.object_type, o.confidence, o.bbox) for o in output.observations]
            timings.append(time.perf_counter() - start)
            present = {"person": any(c[0] == "person" for c in found),
                       "vehicle": any(c[0] in VEHICLES for c in found)}
            for group, tally in counts.items():
                truth = row[group]
                key = "excluded" if truth is None else "tp" if truth and present[group] else "fn" if truth else "fp" if present[group] else "tn"
                tally[key] += 1
            predictions.append({"frame_id": fid, "presence": present,
                                "detections": [{"class": c, "confidence": round(float(s), 5),
                                                "bbox": [round(float(v), 5) for v in box]}
                                               for c, s, box in found]})
    for tally in counts.values():
        tally["precision"] = tally["tp"] / (tally["tp"] + tally["fp"]) if tally["tp"] + tally["fp"] else None
        tally["recall"] = tally["tp"] / (tally["tp"] + tally["fn"]) if tally["tp"] + tally["fn"] else None
    overhead_hits = sum(p["presence"]["vehicle"] for p in predictions if source(p["frame_id"]) in OVERHEAD)
    return {"name": name, "input_size": size, "threshold": threshold, "tiled": tiled,
            "load_s": round(load_s, 3), "mean_frame_s": round(statistics.mean(timings), 3),
            "median_frame_s": round(statistics.median(timings), 3),
            "overhead_vehicle_hits_of_18": overhead_hits, "tile_duplicates_removed": duplicates,
            "counts": counts, "predictions": predictions}


if __name__ == "__main__":
    configs = [("full_640_original", 640, .35, False),
               ("full_960", 960, .35, False),
               ("full_640_low_confidence", 640, .15, False),
               ("tiled_640", 640, .35, True)]
    results = []
    for config in configs:
        result = evaluate_config(*config)
        results.append(result)
        print(json.dumps({k: v for k, v in result.items() if k != "predictions"}), flush=True)
    (Path(__file__).parent / "small_object_results.json").write_text(
        json.dumps({"evaluation_set": "original_30_frame_tuning_set", "results": results}, indent=2))
