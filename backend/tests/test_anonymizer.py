from pathlib import Path
from unittest.mock import MagicMock, patch
import cv2
import numpy as np
import pytest

from app.core.config import settings
from app.services.anonymizer import (
    _decode_yolov8_output,
    _get_classifiers,
    _letterbox,
    anonymize_image,
    reset_onnx_cache,
)


def _create_synthetic_image(path: Path, width: int = 200, height: int = 200) -> Path:
    """Helper creating a test image with high-contrast shapes."""
    img = np.full((height, width, 3), 200, dtype=np.uint8)
    # Add some high-contrast shapes and patterns
    cv2.rectangle(img, (20, 20), (80, 80), (30, 30, 30), -1)
    cv2.circle(img, (140, 140), 40, (10, 200, 10), -1)
    cv2.putText(img, "TEST", (30, 160), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)

    encode_success, buf = cv2.imencode(".jpg", img)
    assert encode_success, "Failed to encode synthetic test image"
    buf.tofile(str(path))
    return path


def test_classifiers_initialization():
    """Verify Haar cascade classifiers load successfully."""
    face_clf, plate_clf = _get_classifiers()
    assert face_clf is not None
    assert not face_clf.empty()
    assert plate_clf is not None
    assert not plate_clf.empty()


def test_anonymize_valid_image_without_detections(tmp_path: Path):
    """Test anonymizing an image that contains no faces or license plates."""
    input_file = _create_synthetic_image(tmp_path / "clean_street.jpg")
    output_file = tmp_path / "clean_street_out.jpg"

    result = anonymize_image(input_file, output_file, force_backend="haar_cascade")

    assert result["faces_detected"] == 0
    assert result["plates_detected"] == 0
    assert result["total_anonymized"] == 0
    assert result["is_blurred"] is False
    assert result["detector_backend"] == "haar_cascade"
    assert output_file.exists()
    assert output_file.stat().st_size > 0

    # Verify output can be read as a valid image
    out_bytes = np.fromfile(str(output_file), dtype=np.uint8)
    decoded = cv2.imdecode(out_bytes, cv2.IMREAD_COLOR)
    assert decoded is not None
    assert decoded.shape == (200, 200, 3)


def test_anonymize_with_mocked_detections(tmp_path: Path):
    """Test Gaussian blur is applied to detected face and license plate bounding boxes."""
    input_file = _create_synthetic_image(tmp_path / "incident_scene.jpg", width=300, height=300)
    output_file = tmp_path / "nested_dir" / "incident_anonymized.jpg"

    face_box = (30, 30, 60, 60)
    plate_box = (150, 150, 80, 40)

    # Mock classifiers via _get_classifiers return value
    mock_face_clf = MagicMock()
    mock_face_clf.detectMultiScale.return_value = [face_box]
    mock_plate_clf = MagicMock()
    mock_plate_clf.detectMultiScale.return_value = [plate_box]

    with patch(
        "app.services.anonymizer._get_classifiers",
        return_value=(mock_face_clf, mock_plate_clf),
    ):
        result = anonymize_image(input_file, output_file, force_backend="haar_cascade")

        assert mock_face_clf.detectMultiScale.called
        assert mock_plate_clf.detectMultiScale.called
        assert result["faces_detected"] == 1
        assert result["plates_detected"] == 1
        assert result["total_anonymized"] == 2
        assert result["is_blurred"] is True
        assert result["detector_backend"] == "haar_cascade"
        assert output_file.exists()

    # Verify that the output image is modified in the blurred regions
    orig_bytes = np.fromfile(str(input_file), dtype=np.uint8)
    orig_img = cv2.imdecode(orig_bytes, cv2.IMREAD_COLOR)

    out_bytes = np.fromfile(str(output_file), dtype=np.uint8)
    out_img = cv2.imdecode(out_bytes, cv2.IMREAD_COLOR)

    # Face ROI should be different because of blur
    x, y, w, h = face_box
    orig_roi = orig_img[y : y + h, x : x + w]
    out_roi = out_img[y : y + h, x : x + w]
    assert not np.array_equal(orig_roi, out_roi), "Face ROI should be blurred and modified"


def test_anonymize_windows_unicode_path(tmp_path: Path):
    """Test reading and writing images with Vietnamese Unicode paths on Windows."""
    unicode_dir = tmp_path / "Đà Nẵng Hải Châu"
    unicode_dir.mkdir(parents=True, exist_ok=True)

    input_file = _create_synthetic_image(unicode_dir / "ảnh_hiện_trường_sự_cố.jpg")
    output_file = unicode_dir / "kết_quả_làm_mờ.jpg"

    result = anonymize_image(input_file, output_file)

    assert result["output_path"] == str(output_file.resolve())
    assert output_file.exists()
    assert output_file.stat().st_size > 0

    out_bytes = np.fromfile(str(output_file), dtype=np.uint8)
    decoded = cv2.imdecode(out_bytes, cv2.IMREAD_COLOR)
    assert decoded is not None


def test_anonymize_non_existent_file(tmp_path: Path):
    """Test FileNotFoundError is raised when input file does not exist."""
    missing_file = tmp_path / "does_not_exist.jpg"
    out_file = tmp_path / "out.jpg"

    with pytest.raises(FileNotFoundError, match="Input image file not found"):
        anonymize_image(missing_file, out_file)


def test_anonymize_empty_file(tmp_path: Path):
    """Test ValueError is raised when input file is empty (0 bytes)."""
    empty_file = tmp_path / "empty.jpg"
    empty_file.touch()
    out_file = tmp_path / "out.jpg"

    with pytest.raises(ValueError, match="Input image file is empty"):
        anonymize_image(empty_file, out_file)


def test_anonymize_invalid_corrupted_image(tmp_path: Path):
    """Test ValueError is raised when file contains non-image data."""
    corrupted_file = tmp_path / "corrupted.jpg"
    corrupted_file.write_text("NOT_AN_IMAGE_CONTENT", encoding="utf-8")
    out_file = tmp_path / "out.jpg"

    with pytest.raises(ValueError, match="Unable to decode image from file"):
        anonymize_image(corrupted_file, out_file)


def test_anonymize_with_even_ksize_normalization(tmp_path: Path):
    """Test passing even ksize tuple is normalized without raising OpenCV assertion."""
    input_file = _create_synthetic_image(tmp_path / "scene.jpg")
    output_file = tmp_path / "out_even.jpg"

    # Even kernel sizes like (30, 30) should be normalized safely
    result = anonymize_image(input_file, output_file, ksize=(30, 30))
    assert result["output_path"] == str(output_file.resolve())
    assert output_file.exists()


def test_letterbox_preserves_aspect_ratio():
    """Verify _letterbox keeps aspect ratio and pads symmetrically to target size."""
    img = np.zeros((320, 640, 3), dtype=np.uint8)
    padded, scale, pad_x, pad_y = _letterbox(img, new_shape=640)

    assert padded.shape == (640, 640, 3)
    assert scale == pytest.approx(1.0)
    assert pad_x == 0
    assert pad_y == 160


def test_decode_yolov8_output_maps_classes_and_applies_nms():
    """Verify YOLOv8 (1, 6, N) tensor decoding, confidence filter, class split, and NMS."""
    # Shape (1, 4 + 2 classes, 4 anchors)
    raw = np.zeros((1, 6, 4), dtype=np.float32)
    # Anchor 0: strong face detection (class 0)
    raw[0, :, 0] = [160.0, 160.0, 80.0, 80.0, 0.90, 0.05]
    # Anchor 1: overlapping weaker face detection -> suppressed by NMS
    raw[0, :, 1] = [164.0, 162.0, 80.0, 80.0, 0.70, 0.02]
    # Anchor 2: strong VN license plate detection (class 1)
    raw[0, :, 2] = [420.0, 360.0, 120.0, 60.0, 0.04, 0.88]
    # Anchor 3: below confidence threshold -> filtered out
    raw[0, :, 3] = [300.0, 300.0, 50.0, 50.0, 0.12, 0.10]

    # With 640x640 input, scale=1, pad=0
    faces, plates = _decode_yolov8_output(
        raw_output=raw,
        img_shape=(640, 640),
        scale=1.0,
        pad_x=0,
        pad_y=0,
        conf_threshold=0.25,
        iou_threshold=0.45,
    )

    assert len(faces) == 1
    assert len(plates) == 1
    assert faces[0] == (120, 120, 80, 80)
    assert plates[0] == (360, 330, 120, 60)


def test_anonymize_uses_tier1_onnx_when_available(tmp_path: Path):
    """When Tier-1 ONNX net succeeds, Haar Cascade must NOT run and ROIs must be blurred."""
    input_file = _create_synthetic_image(tmp_path / "onnx_scene.jpg", width=640, height=640)
    output_file = tmp_path / "onnx_out.jpg"

    raw = np.zeros((1, 6, 2), dtype=np.float32)
    raw[0, :, 0] = [50.0, 50.0, 60.0, 60.0, 0.92, 0.01]  # face overlapping drawn rectangle
    raw[0, :, 1] = [140.0, 140.0, 80.0, 40.0, 0.02, 0.87]  # plate overlapping drawn circle

    mock_net = MagicMock()
    mock_net.forward.return_value = raw

    with (
        patch("app.services.anonymizer._get_onnx_net", return_value=(mock_net, "mock.onnx")),
        patch("app.services.anonymizer._get_classifiers") as mock_haar,
    ):
        result = anonymize_image(input_file, output_file)

    assert result["detector_backend"] == "yolov8n_onnx"
    assert result["faces_detected"] == 1
    assert result["plates_detected"] == 1
    assert result["total_anonymized"] == 2
    assert result["is_blurred"] is True
    assert not mock_haar.called

    orig_img = cv2.imdecode(np.fromfile(str(input_file), dtype=np.uint8), cv2.IMREAD_COLOR)
    out_img = cv2.imdecode(np.fromfile(str(output_file), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert not np.array_equal(orig_img[20:80, 20:80], out_img[20:80, 20:80])


def test_anonymize_falls_back_to_haar_on_onnx_error(tmp_path: Path):
    """If Tier-1 ONNX raises cv2.error during forward(), fall back cleanly to Haar Cascade."""
    reset_onnx_cache()
    input_file = _create_synthetic_image(tmp_path / "fallback_scene.jpg", width=300, height=300)
    output_file = tmp_path / "fallback_out.jpg"

    broken_net = MagicMock()
    broken_net.forward.side_effect = cv2.error("mock ONNX runtime failure")

    mock_face_clf = MagicMock()
    mock_face_clf.detectMultiScale.return_value = []
    mock_plate_clf = MagicMock()
    mock_plate_clf.detectMultiScale.return_value = [(150, 150, 80, 40)]

    with (
        patch("app.services.anonymizer._get_onnx_net", return_value=(broken_net, "broken.onnx")),
        patch("app.services.anonymizer._get_classifiers", return_value=(mock_face_clf, mock_plate_clf)),
    ):
        result = anonymize_image(input_file, output_file)

    assert result["detector_backend"] == "haar_cascade"
    assert result["plates_detected"] == 1
    assert result["is_blurred"] is True


def test_anonymize_missing_onnx_model_uses_haar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """When PRIVACY_ONNX_MODEL_PATH points to a non-existent file, fall back to Haar Cascade."""
    reset_onnx_cache()
    monkeypatch.setattr(settings, "PRIVACY_ONNX_MODEL_PATH", str(tmp_path / "missing.onnx"))
    input_file = _create_synthetic_image(tmp_path / "no_model.jpg")
    output_file = tmp_path / "no_model_out.jpg"

    result = anonymize_image(input_file, output_file)
    assert result["detector_backend"] == "haar_cascade"
    assert output_file.exists()


def test_decode_yolov8_output_supports_transposed_shape():
    """Verify transposed (1, N, 6) YOLOv8 output decodes identically."""
    raw = np.zeros((1, 8, 6), dtype=np.float32)
    raw[0, 0] = [160.0, 160.0, 80.0, 80.0, 0.91, 0.02]
    raw[0, 1] = [400.0, 300.0, 100.0, 50.0, 0.03, 0.85]

    faces, plates = _decode_yolov8_output(
        raw_output=raw,
        img_shape=(640, 640),
        scale=1.0,
        pad_x=0,
        pad_y=0,
        conf_threshold=0.25,
        iou_threshold=0.45,
    )
    assert faces == [(120, 120, 80, 80)]
    assert plates == [(350, 275, 100, 50)]


def test_anonymize_corrupt_onnx_file_falls_back_to_haar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A non-empty corrupt .onnx file must fall back safely to Haar Cascade."""
    reset_onnx_cache()
    corrupt_model = tmp_path / "corrupt.onnx"
    corrupt_model.write_bytes(b"NOT_A_VALID_ONNX_PROTOBUF_MODEL")
    monkeypatch.setattr(settings, "PRIVACY_ONNX_MODEL_PATH", str(corrupt_model))

    input_file = _create_synthetic_image(tmp_path / "corrupt_scene.jpg")
    output_file = tmp_path / "corrupt_out.jpg"

    result = anonymize_image(input_file, output_file)
    assert result["detector_backend"] == "haar_cascade"
    assert output_file.exists()


def test_get_onnx_net_reloads_when_mtime_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify _get_onnx_net() invalidates cache when the model file mtime changes."""
    import os
    from app.services.anonymizer import _get_onnx_net

    reset_onnx_cache()
    model_file = tmp_path / "privacy_yolov8n.onnx"
    model_file.write_bytes(b"dummy-v1")
    monkeypatch.setattr(settings, "PRIVACY_ONNX_MODEL_PATH", str(model_file))

    net_v1 = MagicMock()
    net_v2 = MagicMock()
    with patch("app.services.anonymizer.cv2.dnn.readNetFromONNX", side_effect=[net_v1, net_v2]) as mock_read:
        loaded1, _ = _get_onnx_net()
        loaded1_cached, _ = _get_onnx_net()
        assert loaded1 is net_v1
        assert loaded1_cached is net_v1
        assert mock_read.call_count == 1

        # Bump mtime to simulate hot-swapping weights
        new_mtime = model_file.stat().st_mtime + 10.0
        os.utime(model_file, (new_mtime, new_mtime))
        loaded2, _ = _get_onnx_net()
        assert loaded2 is net_v2
        assert mock_read.call_count == 2
    reset_onnx_cache()
