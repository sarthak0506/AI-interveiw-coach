"""Per-frame camera analysis: phone and people (YOLO11n) plus face and gaze (MediaPipe).

Everything detector-specific lives in VisionAnalyzer so the detector can be
swapped (Ultralytics YOLO is AGPL-3.0). Frames are analysed in memory only.
"""
import math
from pathlib import Path

import cv2
import numpy as np

from app.config import settings as app_settings
from app.live.integrity import FrameObservation

BACKEND_DIR = Path(__file__).resolve().parents[2]
PHONE_CLASS = 67
PERSON_CLASS = 0
INPUT_SIZE = 640
GAZE_BLENDSHAPES = (
    "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight",
    "eyeLookUpLeft", "eyeLookUpRight", "eyeLookDownLeft", "eyeLookDownRight",
)


def vision_root() -> Path:
    path = Path(app_settings.vision_models_dir)
    return path if path.is_absolute() else BACKEND_DIR / path


def yolo_path() -> Path:
    return vision_root() / "yolo11n.onnx"


def face_landmarker_path() -> Path:
    return vision_root() / "face_landmarker.task"


def parse_yolo_output(output: np.ndarray, conf: float, iou: float = 0.45) -> tuple[float, int]:
    """Return (max phone confidence, person count after NMS) from a (1, 84, N) YOLO output."""
    predictions = output[0].T
    scores = predictions[:, 4:]
    phone = float(scores[:, PHONE_CLASS].max()) if len(scores) else 0.0

    person_scores = scores[:, PERSON_CLASS]
    keep = person_scores >= conf
    if not keep.any():
        return phone, 0
    boxes = predictions[keep, :4]
    xywh = [[float(cx - w / 2), float(cy - h / 2), float(w), float(h)] for cx, cy, w, h in boxes]
    indices = cv2.dnn.NMSBoxes(xywh, person_scores[keep].astype(float).tolist(), conf, iou)
    return phone, len(indices)


def head_pose_degrees(matrix: np.ndarray) -> tuple[float, float]:
    """Return (yaw, pitch) in degrees from a 4x4 facial transformation matrix."""
    rotation = np.asarray(matrix, dtype=float)[:3, :3]
    yaw = math.degrees(math.atan2(-rotation[2, 0], math.hypot(rotation[0, 0], rotation[1, 0])))
    pitch = math.degrees(math.atan2(rotation[2, 1], rotation[2, 2]))
    return yaw, pitch


def _letterbox(rgb: np.ndarray) -> np.ndarray:
    height, width = rgb.shape[:2]
    scale = INPUT_SIZE / max(height, width)
    resized = cv2.resize(rgb, (round(width * scale), round(height * scale)))
    canvas = np.full((INPUT_SIZE, INPUT_SIZE, 3), 114, np.uint8)
    canvas[: resized.shape[0], : resized.shape[1]] = resized
    return (canvas.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]


class VisionAnalyzer:
    def __init__(self, settings=app_settings) -> None:
        import onnxruntime
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions

        self._settings = settings
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self._yolo = onnxruntime.InferenceSession(
            str(yolo_path()), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self._yolo_input = self._yolo.get_inputs()[0].name
        self._faces = FaceLandmarker.create_from_options(FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(face_landmarker_path())),
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
            num_faces=2,
        ))

    def analyze(self, rgb: np.ndarray) -> FrameObservation:
        import mediapipe as mp

        s = self._settings
        output = self._yolo.run(None, {self._yolo_input: _letterbox(rgb)})[0]
        phone, people = parse_yolo_output(output, conf=s.live_person_conf)

        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        result = self._faces.detect(image)
        face_count = len(result.face_landmarks)
        looking_away = False
        if face_count:
            if result.facial_transformation_matrixes:
                yaw, pitch = head_pose_degrees(result.facial_transformation_matrixes[0])
                looking_away = abs(yaw) > s.live_yaw_degrees or abs(pitch) > s.live_pitch_degrees
            if result.face_blendshapes and not looking_away:
                looking_away = any(
                    shape.category_name in GAZE_BLENDSHAPES and shape.score >= s.live_gaze_blendshape
                    for shape in result.face_blendshapes[0]
                )
        return FrameObservation(
            face_count=face_count, person_count=people, phone_conf=phone, looking_away=looking_away
        )

    def close(self) -> None:
        self._faces.close()
