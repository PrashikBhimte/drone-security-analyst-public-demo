"""CPU-only provisional person detector; never asserts a real-world identity."""

from dataclasses import replace

import cv2
import numpy as np
from pathlib import Path

from app.domain.models import Frame, Observation
from app.inference.zones import assign_zone


class HogPersonDetector:
    model_version = "opencv_hog_default_people_v1"

    def __init__(self) -> None:
        self._hog = cv2.HOGDescriptor()
        self._hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    def detect(self, frame: Frame) -> Frame:
        if not frame.image_path:
            raise ValueError("Detector requires a sampled image")
        image = cv2.imread(frame.image_path)
        if image is None:
            raise ValueError(f"Cannot read sampled image for {frame.frame_id}")
        height, width = image.shape[:2]
        scale = min(1.0, 960 / max(height, width))
        if scale < 1:
            image = cv2.resize(image, None, fx=scale, fy=scale)
        boxes, weights = self._hog.detectMultiScale(image, winStride=(8, 8), padding=(8, 8), scale=1.08)
        observations = []
        for (x, y, w, h), score in zip(boxes, weights):
            if float(score) < 0.4:
                continue
            observations.append(Observation("person", frame.telemetry.get("location", "yard"),
                                            "present", bbox=(x / scale / width, y / scale / height,
                                                             (x + w) / scale / width, (y + h) / scale / height),
                                            confidence=None))  # HOG margin is not a calibrated probability.
        return replace(frame, observations=tuple(observations), source="video_detection",
                       description="Video frame analyzed by provisional person detector",
                       telemetry={**frame.telemetry, "model_version": self.model_version})


class YoloXDetector:
    """OpenCV Zoo YOLOX-S COCO model, Apache-2.0; no identity or intent claims."""

    model_version = "opencv_zoo_yolox_s_2022nov"
    classes = {0: "person", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}

    def __init__(self, model_path: str | Path, *, confidence: float = 0.35,
                 zones: dict[str, list[list[float]]] | None = None,
                 input_size: int = 640) -> None:
        if not 0 < confidence < 1:
            raise ValueError("Confidence threshold must be in (0,1)")
        if input_size not in (640, 960):
            raise ValueError("Only verified 640 and 960 pixel YOLOX inputs are supported")
        self.net = cv2.dnn.readNet(str(model_path))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        self.confidence = confidence
        self.input_size = input_size
        self.zones = zones or {}
        grids, strides = [], []
        for stride in (8, 16, 32):
            yy, xx = np.meshgrid(np.arange(input_size // stride), np.arange(input_size // stride))
            grid = np.stack((yy, xx), 2).reshape(-1, 2)
            grids.append(grid)
            strides.append(np.full((len(grid), 1), stride))
        self.grid = np.concatenate(grids)
        self.strides = np.concatenate(strides)

    def detect(self, frame: Frame) -> Frame:
        if not frame.image_path:
            raise ValueError("Detector requires a sampled image")
        image = cv2.imread(frame.image_path)
        if image is None:
            raise ValueError(f"Cannot read {frame.image_path}")
        height, width = image.shape[:2]
        size = self.input_size
        ratio = min(size / height, size / width)
        resized = cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2RGB),
                             (int(width * ratio), int(height * ratio))).astype(np.float32)
        padded = np.full((size, size, 3), 114, np.float32)
        padded[:resized.shape[0], :resized.shape[1]] = resized
        self.net.setInput(np.transpose(padded, (2, 0, 1))[None])
        output = self.net.forward()[0].copy()
        output[:, :2] = (output[:, :2] + self.grid) * self.strides
        output[:, 2:4] = np.exp(output[:, 2:4]) * self.strides
        scores = output[:, 4:5] * output[:, 5:]
        class_ids = scores.argmax(axis=1)
        best_scores = scores.max(axis=1)
        xywh = np.stack((output[:, 0] - output[:, 2] / 2,
                         output[:, 1] - output[:, 3] / 2,
                         output[:, 2], output[:, 3]), axis=1)
        keep = cv2.dnn.NMSBoxesBatched(xywh.tolist(), best_scores.tolist(), class_ids.tolist(),
                                       self.confidence, 0.5)
        observations = []
        for idx in np.asarray(keep).flatten():
            kind = self.classes.get(int(class_ids[idx]))
            if kind is None:
                continue
            x, y, w, h = xywh[idx] / ratio
            box = (max(0., float(x / width)), max(0., float(y / height)),
                   min(1., float((x + w) / width)), min(1., float((y + h) / height)))
            if box[0] >= box[2] or box[1] >= box[3]:
                continue
            observations.append(Observation(kind, assign_zone(box, self.zones), "present",
                                            bbox=box, confidence=float(best_scores[idx])))
        return replace(frame, observations=tuple(observations), source="video_detection",
                       description="Video frame analyzed by YOLOX-S detector",
                       telemetry={**frame.telemetry, "model_version": self.model_version,
                                  "zone_basis": "image_space_demo"})
