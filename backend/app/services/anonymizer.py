import logging
import os
import threading
from pathlib import Path
from typing import Literal, TypedDict
import cv2
import numpy as np

from app.core.config import settings

logger = logging.getLogger(__name__)

DetectorBackend = Literal["yolov8n_onnx", "haar_cascade"]


class AnonymizationResult(TypedDict):
    faces_detected: int
    plates_detected: int
    total_anonymized: int
    output_path: str
    is_blurred: bool
    detector_backend: DetectorBackend


# Initialize Haar Cascade models from cv2 data directory (Tier-2 fallback)
_FACE_CASCADE_PATH = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
_PLATE_CASCADE_PATH = os.path.join(cv2.data.haarcascades, "haarcascade_russian_plate_number.xml")

_face_cascade: cv2.CascadeClassifier | None = None
_plate_cascade: cv2.CascadeClassifier | None = None

# Cached Tier-1 YOLOv8n-ONNX network state (protected by _onnx_lock for thread safety)
_onnx_lock = threading.Lock()
_onnx_net: cv2.dnn.Net | None = None
_onnx_loaded_path: str | None = None
_onnx_loaded_mtime: float | None = None
_onnx_warned_key: str | None = None

# Backend root (backend/) for resolving relative PRIVACY_ONNX_MODEL_PATH
_BACKEND_ROOT = Path(__file__).resolve().parents[2]


def reset_onnx_cache() -> None:
    """Clear the cached ONNX network (used by tests or after hot-swapping weights)."""
    global _onnx_net, _onnx_loaded_path, _onnx_loaded_mtime, _onnx_warned_key
    with _onnx_lock:
        _onnx_net = None
        _onnx_loaded_path = None
        _onnx_loaded_mtime = None
        _onnx_warned_key = None


def _get_classifiers() -> tuple[cv2.CascadeClassifier, cv2.CascadeClassifier]:
    """Lazy-load and cache OpenCV CascadeClassifiers."""
    global _face_cascade, _plate_cascade

    if _face_cascade is None:
        if not os.path.exists(_FACE_CASCADE_PATH):
            raise FileNotFoundError(f"Haar cascade XML not found: {_FACE_CASCADE_PATH}")
        _face_cascade = cv2.CascadeClassifier(_FACE_CASCADE_PATH)
        if _face_cascade.empty():
            raise RuntimeError(f"Failed to load face cascade from: {_FACE_CASCADE_PATH}")

    if _plate_cascade is None:
        if not os.path.exists(_PLATE_CASCADE_PATH):
            raise FileNotFoundError(f"Haar cascade XML not found: {_PLATE_CASCADE_PATH}")
        _plate_cascade = cv2.CascadeClassifier(_PLATE_CASCADE_PATH)
        if _plate_cascade.empty():
            raise RuntimeError(f"Failed to load plate cascade from: {_PLATE_CASCADE_PATH}")

    return _face_cascade, _plate_cascade


def _resolve_onnx_model_path() -> Path | None:
    """Resolve PRIVACY_ONNX_MODEL_PATH relative to backend/ or CWD; return None if missing/empty."""
    raw = (settings.PRIVACY_ONNX_MODEL_PATH or "").strip()
    if not raw:
        return None
    candidate = Path(raw)
    search_paths = [candidate] if candidate.is_absolute() else [candidate, _BACKEND_ROOT / candidate]
    for path in search_paths:
        resolved = path.resolve()
        if resolved.is_file() and resolved.stat().st_size > 0:
            return resolved
    return None


def _get_onnx_net() -> tuple[cv2.dnn.Net | None, str | None]:
    """Lazy-load and cache the YOLOv8n-ONNX network via OpenCV DNN.

    Automatically reloads if the configured path or file mtime changes (hot-swap friendly).
    """
    global _onnx_net, _onnx_loaded_path, _onnx_loaded_mtime, _onnx_warned_key

    model_path = _resolve_onnx_model_path()
    if model_path is None:
        return None, None

    path_str = str(model_path)
    mtime = model_path.stat().st_mtime

    with _onnx_lock:
        if _onnx_net is not None and _onnx_loaded_path == path_str and _onnx_loaded_mtime == mtime:
            return _onnx_net, path_str

        try:
            # Read into a uint8 NumPy buffer so Windows Unicode paths work cleanly
            # without triggering OpenCV 4.13/4.14 Python `bytes` binding crashes.
            model_buffer = np.frombuffer(model_path.read_bytes(), dtype=np.uint8)
            net = cv2.dnn.readNetFromONNX(model_buffer)
            net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
            net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
            _onnx_net = net
            _onnx_loaded_path = path_str
            _onnx_loaded_mtime = mtime
            _onnx_warned_key = None
            logger.info("Loaded Tier-1 YOLOv8n-ONNX privacy model from %s", path_str)
            return _onnx_net, path_str
        except (cv2.error, OSError, TypeError) as exc:
            warn_key = f"load:{path_str}:{mtime}"
            if _onnx_warned_key != warn_key:
                logger.warning(
                    "Failed to load YOLOv8n-ONNX privacy model at %s (%s). Falling back to Haar Cascade.",
                    path_str,
                    exc,
                )
                _onnx_warned_key = warn_key
            _onnx_net = None
            _onnx_loaded_path = None
            _onnx_loaded_mtime = None
            return None, None


def _letterbox(
    image: np.ndarray,
    new_shape: int = 640,
    color: tuple[int, int, int] = (114, 114, 114),
) -> tuple[np.ndarray, float, int, int]:
    """Resize image preserving aspect ratio and pad symmetrically to (new_shape, new_shape)."""
    img_h, img_w = image.shape[:2]
    scale = min(new_shape / img_h, new_shape / img_w)
    new_w = max(1, int(round(img_w * scale)))
    new_h = max(1, int(round(img_h * scale)))

    resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    pad_x = (new_shape - new_w) // 2
    pad_y = (new_shape - new_h) // 2

    canvas = np.full((new_shape, new_shape, 3), color, dtype=np.uint8)
    canvas[pad_y : pad_y + new_h, pad_x : pad_x + new_w] = resized
    return canvas, scale, pad_x, pad_y


def _nms_boxes(
    boxes: list[tuple[int, int, int, int]],
    scores: list[float],
    conf_threshold: float,
    iou_threshold: float,
) -> list[tuple[int, int, int, int]]:
    """Run OpenCV NMSBoxes safely across 1D/2D/empty return formats."""
    if not boxes:
        return []
    indices = cv2.dnn.NMSBoxes(
        bboxes=[list(b) for b in boxes],
        scores=scores,
        score_threshold=conf_threshold,
        nms_threshold=iou_threshold,
    )
    if indices is None or len(indices) == 0:
        return []
    flat = np.asarray(indices).reshape(-1).tolist()
    return [boxes[int(idx)] for idx in flat]


def _decode_yolov8_output(
    raw_output: np.ndarray,
    img_shape: tuple[int, int],
    scale: float,
    pad_x: int,
    pad_y: int,
    conf_threshold: float,
    iou_threshold: float,
) -> tuple[list[tuple[int, int, int, int]], list[tuple[int, int, int, int]]]:
    """Decode YOLOv8 ONNX output tensor into NMS-filtered (face_boxes, plate_boxes).

    Supports shapes:
      - (1, 4 + num_classes, num_anchors)  [standard Ultralytics YOLOv8 export]
      - (4 + num_classes, num_anchors)
      - (1, num_anchors, 4 + num_classes)  [transposed fallback]
    Class mapping:
      - 0: face
      - 1: vn_license_plate
    """
    preds = np.asarray(raw_output, dtype=np.float32)
    if preds.ndim == 3:
        preds = preds[0]
    if preds.ndim != 2:
        raise ValueError(f"Unexpected YOLOv8 output ndim={preds.ndim}, shape={raw_output.shape}")

    # Standard Ultralytics YOLOv8 export has shape (4 + C, N).
    # Transpose when channel-first (either standard N > 4+C, or compact 2-class test tensors with 5/6 channels).
    if (preds.shape[0] < preds.shape[1] and preds.shape[0] >= 5) or (
        preds.shape[0] in (5, 6) and preds.shape[1] < preds.shape[0]
    ):
        preds = preds.T

    if preds.shape[1] < 5:
        raise ValueError(f"Unexpected YOLOv8 prediction vector width={preds.shape[1]}")

    boxes_xywh = preds[:, :4]
    class_scores = preds[:, 4:]
    num_classes = class_scores.shape[1]

    img_h, img_w = img_shape
    raw_face_boxes: list[tuple[int, int, int, int]] = []
    raw_face_scores: list[float] = []
    raw_plate_boxes: list[tuple[int, int, int, int]] = []
    raw_plate_scores: list[float] = []

    if num_classes == 1:
        class_ids = np.zeros(preds.shape[0], dtype=np.int32)
        confs = class_scores[:, 0]
    else:
        class_ids = np.argmax(class_scores, axis=1)
        confs = class_scores[np.arange(preds.shape[0]), class_ids]

    keep_indices = np.where(confs >= conf_threshold)[0]
    for i in keep_indices:
        cls_id = int(class_ids[i])
        if cls_id not in (0, 1):
            continue
        score = float(confs[i])
        cx, cy, bw, bh = boxes_xywh[i]

        # Undo letterbox padding and scaling back to original image pixels
        x1 = int(round((float(cx) - float(bw) / 2.0 - pad_x) / scale))
        y1 = int(round((float(cy) - float(bh) / 2.0 - pad_y) / scale))
        x2 = int(round((float(cx) + float(bw) / 2.0 - pad_x) / scale))
        y2 = int(round((float(cy) + float(bh) / 2.0 - pad_y) / scale))

        x1 = max(0, min(img_w - 1, x1))
        y1 = max(0, min(img_h - 1, y1))
        x2 = max(0, min(img_w, x2))
        y2 = max(0, min(img_h, y2))

        w = x2 - x1
        h = y2 - y1
        if w < 4 or h < 4:
            continue

        if cls_id == 0:
            raw_face_boxes.append((x1, y1, w, h))
            raw_face_scores.append(score)
        else:
            raw_plate_boxes.append((x1, y1, w, h))
            raw_plate_scores.append(score)

    face_boxes = _nms_boxes(raw_face_boxes, raw_face_scores, conf_threshold, iou_threshold)
    plate_boxes = _nms_boxes(raw_plate_boxes, raw_plate_scores, conf_threshold, iou_threshold)
    return face_boxes, plate_boxes


def _detect_with_onnx(
    image: np.ndarray,
) -> tuple[list[tuple[int, int, int, int]], list[tuple[int, int, int, int]]] | None:
    """Run Tier-1 YOLOv8n-ONNX inference. Returns None if model unavailable or fails."""
    global _onnx_warned_key

    net, model_key = _get_onnx_net()
    if net is None:
        return None

    input_size = max(32, int(settings.PRIVACY_ONNX_INPUT_SIZE))
    conf_thresh = float(settings.PRIVACY_ONNX_CONF_THRESHOLD)
    iou_thresh = float(settings.PRIVACY_ONNX_IOU_THRESHOLD)

    try:
        padded, scale, pad_x, pad_y = _letterbox(image, new_shape=input_size)
        blob = cv2.dnn.blobFromImage(
            padded,
            scalefactor=1.0 / 255.0,
            size=(input_size, input_size),
            mean=(0, 0, 0),
            swapRB=True,
            crop=False,
        )
        with _onnx_lock:
            net.setInput(blob)
            raw_output = net.forward()
        return _decode_yolov8_output(
            raw_output=raw_output,
            img_shape=(image.shape[0], image.shape[1]),
            scale=scale,
            pad_x=pad_x,
            pad_y=pad_y,
            conf_threshold=conf_thresh,
            iou_threshold=iou_thresh,
        )
    except (cv2.error, ValueError, RuntimeError) as exc:
        warn_key = f"infer:{model_key}"
        if _onnx_warned_key != warn_key:
            logger.warning(
                "YOLOv8n-ONNX inference failed (%s). Falling back to Haar Cascade.",
                exc,
            )
            _onnx_warned_key = warn_key
        return None


def _detect_with_haar(
    image: np.ndarray,
) -> tuple[list[tuple[int, int, int, int]], list[tuple[int, int, int, int]]]:
    """Tier-2 OpenCV Haar Cascade fallback for faces and license plates."""
    face_classifier, plate_classifier = _get_classifiers()
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    raw_faces = face_classifier.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(30, 30),
    )
    face_boxes: list[tuple[int, int, int, int]] = (
        [(int(x), int(y), int(w), int(h)) for (x, y, w, h) in raw_faces]
        if len(raw_faces) > 0
        else []
    )

    raw_plates = plate_classifier.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(30, 30),
    )
    plate_boxes: list[tuple[int, int, int, int]] = (
        [(int(x), int(y), int(w), int(h)) for (x, y, w, h) in raw_plates]
        if len(raw_plates) > 0
        else []
    )
    return face_boxes, plate_boxes


def anonymize_image(
    input_path: Path | str,
    output_path: Path | str,
    ksize: tuple[int, int] = (35, 35),
    force_backend: DetectorBackend | None = None,
) -> AnonymizationResult:
    """Detect faces and license plates and apply Gaussian blur to anonymize them.

    Complies with Decree 13/2023/ND-CP regarding personal data protection.
    Runs a two-tier local pipeline with zero extra heavy dependencies:
      - Tier 1: Custom-trained YOLOv8n-ONNX (`0: face`, `1: vn_license_plate`) via `cv2.dnn`
      - Tier 2: OpenCV Haar Cascade fallback when ONNX weights are absent or fail
    Uses numpy.fromfile and cv2.imdecode / cv2.imencode to properly handle Windows Unicode paths.
    """
    input_path_obj = Path(input_path).resolve()
    if not input_path_obj.is_file():
        raise FileNotFoundError(f"Input image file not found: {input_path}")

    file_bytes = np.fromfile(str(input_path_obj), dtype=np.uint8)
    if file_bytes.size == 0:
        raise ValueError(f"Input image file is empty: {input_path}")

    image = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"Unable to decode image from file: {input_path}")

    detector_backend: DetectorBackend = "haar_cascade"
    face_boxes: list[tuple[int, int, int, int]]
    plate_boxes: list[tuple[int, int, int, int]]

    if force_backend == "haar_cascade":
        face_boxes, plate_boxes = _detect_with_haar(image)
    else:
        onnx_result = _detect_with_onnx(image)
        if onnx_result is not None:
            face_boxes, plate_boxes = onnx_result
            detector_backend = "yolov8n_onnx"
        else:
            face_boxes, plate_boxes = _detect_with_haar(image)
            detector_backend = "haar_cascade"

    all_boxes = face_boxes + plate_boxes
    img_h, img_w = image.shape[:2]

    for x, y, w, h in all_boxes:
        x1 = max(0, x)
        y1 = max(0, y)
        x2 = min(img_w, x + w)
        y2 = min(img_h, y + h)

        roi_w = x2 - x1
        roi_h = y2 - y1

        if roi_w > 0 and roi_h > 0:
            # Gaussian blur kernel size must be odd and <= ROI dimension to prevent OpenCV assertions
            raw_kw, raw_kh = ksize
            target_kw = raw_kw if raw_kw % 2 == 1 else max(1, raw_kw - 1)
            target_kh = raw_kh if raw_kh % 2 == 1 else max(1, raw_kh - 1)

            kw = target_kw if roi_w >= target_kw else (roi_w if roi_w % 2 == 1 else roi_w - 1)
            kh = target_kh if roi_h >= target_kh else (roi_h if roi_h % 2 == 1 else roi_h - 1)
            kw = max(1, kw)
            kh = max(1, kh)

            roi = image[y1:y2, x1:x2]
            blurred_roi = cv2.GaussianBlur(roi, (kw, kh), 0)
            image[y1:y2, x1:x2] = blurred_roi

    output_path_obj = Path(output_path).resolve()
    output_path_obj.parent.mkdir(parents=True, exist_ok=True)

    ext = output_path_obj.suffix.lower() or ".jpg"
    encode_success, encoded_buf = cv2.imencode(ext, image)
    if not encode_success:
        raise ValueError(f"Failed to encode anonymized image to format: {ext}")

    encoded_buf.tofile(str(output_path_obj))

    total_count = len(face_boxes) + len(plate_boxes)
    return {
        "faces_detected": len(face_boxes),
        "plates_detected": len(plate_boxes),
        "total_anonymized": total_count,
        "output_path": str(output_path_obj),
        "is_blurred": total_count > 0,
        "detector_backend": detector_backend,
    }


def blur_normalized_boxes(
    input_path: Path | str,
    output_path: Path | str,
    boxes: list[dict[str, object]],
    ksize: tuple[int, int] = (45, 45),
) -> tuple[int, int]:
    """Apply Gaussian blur to normalized [ymin, xmin, ymax, xmax] (0-1000) privacy boxes.

    Returns (extra_faces_blurred, extra_plates_blurred).
    """
    if not boxes:
        return 0, 0

    input_path_obj = Path(input_path).resolve()
    if not input_path_obj.is_file():
        return 0, 0

    file_bytes = np.fromfile(str(input_path_obj), dtype=np.uint8)
    image = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)
    if image is None:
        return 0, 0

    img_h, img_w = image.shape[:2]
    faces = 0
    plates = 0

    for item in boxes:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "")).strip().lower()
        is_plate = "plate" in label or "bien" in label
        is_face = "face" in label or "mat" in label
        if not (is_plate or is_face):
            continue

        raw_box = item.get("box_2d")
        if not isinstance(raw_box, (list, tuple)) or len(raw_box) != 4:
            continue
        try:
            ymin, xmin, ymax, xmax = [float(v) for v in raw_box]
        except (TypeError, ValueError):
            continue
        if ymax <= ymin or xmax <= xmin:
            continue

        # Reject oversized boxes (e.g., whole person/vehicle/background) — only blur tight faces/plates
        norm_h = (ymax - ymin) / 1000.0
        norm_w = (xmax - xmin) / 1000.0
        if norm_w > 0.35 or norm_h > 0.35 or (norm_w * norm_h) > 0.12:
            continue

        # Convert 0-1000 normalized coordinates to pixel coordinates with tight 2% padding
        pad_y = (ymax - ymin) * 0.02
        pad_x = (xmax - xmin) * 0.02
        y1 = max(0, int(((ymin - pad_y) / 1000.0) * img_h))
        x1 = max(0, int(((xmin - pad_x) / 1000.0) * img_w))
        y2 = min(img_h, int(((ymax + pad_y) / 1000.0) * img_h))
        x2 = min(img_w, int(((xmax + pad_x) / 1000.0) * img_w))

        roi_w = x2 - x1
        roi_h = y2 - y1
        if roi_w < 4 or roi_h < 4:
            continue

        raw_kw, raw_kh = ksize
        kw = min(raw_kw, roi_w)
        kh = min(raw_kh, roi_h)
        kw = max(3, kw if kw % 2 == 1 else kw - 1)
        kh = max(3, kh if kh % 2 == 1 else kh - 1)

        roi = image[y1:y2, x1:x2]
        image[y1:y2, x1:x2] = cv2.GaussianBlur(roi, (kw, kh), 0)

        if is_plate:
            plates += 1
        else:
            faces += 1

    if faces + plates == 0:
        return 0, 0

    output_path_obj = Path(output_path).resolve()
    output_path_obj.parent.mkdir(parents=True, exist_ok=True)
    ext = output_path_obj.suffix.lower() or ".jpg"
    ok, encoded_buf = cv2.imencode(ext, image)
    if ok:
        encoded_buf.tofile(str(output_path_obj))
    return faces, plates
