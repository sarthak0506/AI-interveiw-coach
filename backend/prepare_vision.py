"""Download the live-interview vision models once, then validate they load offline."""
from pathlib import Path
import tempfile
import urllib.request

from app.live.vision import face_landmarker_path, yolo_path

YOLO_URL = "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo11n.onnx"
FACE_LANDMARKER_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)


def _download(url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {target.name} (first run only)...", flush=True)
    with urllib.request.urlopen(url, timeout=60) as response, tempfile.NamedTemporaryFile(
        dir=target.parent, delete=False
    ) as handle:
        while chunk := response.read(1 << 20):
            handle.write(chunk)
    Path(handle.name).replace(target)


def _validate() -> None:
    import onnxruntime
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions

    onnxruntime.InferenceSession(str(yolo_path()), providers=["CPUExecutionProvider"])
    options = FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(face_landmarker_path())))
    FaceLandmarker.create_from_options(options).close()


def main() -> None:
    for url, path in ((YOLO_URL, yolo_path()), (FACE_LANDMARKER_URL, face_landmarker_path())):
        if not path.exists() or path.stat().st_size == 0:
            _download(url, path)
    _validate()
    print("Vision models are ready.", flush=True)


if __name__ == "__main__":
    main()
