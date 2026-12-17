import argparse
import json

from app.domain.pipeline import process
from app.ingest.video import load_video_frames
from app.inference.detector import HogPersonDetector, YoloXDetector
from app.ingest.video import ROOT, MANIFEST
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("source", choices=["driveway_entry", "driveway_overview", "people_walk", "parked_car", "clear_car"])
parser.add_argument("--save-frames", action="store_true")
parser.add_argument("--detect-people", action="store_true")
parser.add_argument("--detector", choices=["none", "hog", "yolox"], default="none")
parser.add_argument("--sample-every", type=int, default=1)
args = parser.parse_args()
detector_name = "hog" if args.detect_people else args.detector
frames = load_video_frames(args.source, save_frames=args.save_frames or detector_name != "none",
                           sample_interval_s=args.sample_every)
if detector_name != "none":
    if detector_name == "hog":
        detector = HogPersonDetector()
    else:
        import json
        manifest = json.loads(MANIFEST.read_text())
        detector = YoloXDetector(ROOT / "models" / "yolox_s_opencv.onnx",
                                 zones=manifest[args.source].get("zones", {}))
    frames = tuple(detector.detect(frame) for frame in frames)
result = process(frames)
print(json.dumps({"frame_count": len(result["frames"]), "first": result["frames"][0],
                  "last": result["frames"][-1], "alert_count": len(result["alerts"]),
                  "detection_count": sum(len(frame.observations) for frame in frames),
                  "trace_steps": len(result["trace"])}, indent=2))
