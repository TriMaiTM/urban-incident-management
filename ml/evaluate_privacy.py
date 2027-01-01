#!/usr/bin/env python3
"""Local CPU benchmark comparing Haar Cascade vs custom YOLOv8n-ONNX privacy anonymizer.

Generates side-by-side comparison images (Original | Haar Cascade | YOLOv8n-ONNX)
and a Markdown report `benchmark_report.md` ready for thesis defense slides.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings
from app.services.anonymizer import anonymize_image, reset_onnx_cache

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def _read_image(path: Path) -> np.ndarray:
    buf = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Failed to decode image: {path}")
    return img


def _label_panel(img: np.ndarray, text: str) -> np.ndarray:
    panel = img.copy()
    cv2.rectangle(panel, (0, 0), (panel.shape[1], 36), (17, 17, 17), -1)
    cv2.putText(
        panel,
        text,
        (10, 25),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    return panel


def evaluate_directory(images_dir: Path, output_dir: Path, onnx_path: Path | None = None) -> Path:
    """Benchmark Haar Cascade vs YOLOv8n-ONNX across all images in images_dir."""
    prev_onnx_path = settings.PRIVACY_ONNX_MODEL_PATH
    if onnx_path is not None:
        settings.PRIVACY_ONNX_MODEL_PATH = str(onnx_path.resolve())
        reset_onnx_cache()

    try:
        image_paths = sorted(
            p for p in images_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
        )
        if not image_paths:
            raise FileNotFoundError(f"No images found in {images_dir}")

        output_dir.mkdir(parents=True, exist_ok=True)
        rows: list[str] = []
        haar_ms_all: list[float] = []
        onnx_ms_all: list[float] = []

        with tempfile.TemporaryDirectory(prefix="privacy_eval_") as tmp:
            tmp_root = Path(tmp)
            for img_path in image_paths:
                orig = _read_image(img_path)

                t0 = time.perf_counter()
                haar_out = tmp_root / f"{img_path.stem}_haar.jpg"
                haar_res = anonymize_image(img_path, haar_out, force_backend="haar_cascade")
                haar_ms = (time.perf_counter() - t0) * 1000.0
                haar_ms_all.append(haar_ms)
                haar_img = _read_image(haar_out)

                t1 = time.perf_counter()
                onnx_out = tmp_root / f"{img_path.stem}_onnx.jpg"
                onnx_res = anonymize_image(img_path, onnx_out)
                onnx_ms = (time.perf_counter() - t1) * 1000.0
                onnx_ms_all.append(onnx_ms)
                onnx_img = _read_image(onnx_out)

                # Save side-by-side comparison grid
                p_orig = _label_panel(orig, "Original")
                p_haar = _label_panel(
                    haar_img,
                    f"Haar ({haar_res['faces_detected']}F/{haar_res['plates_detected']}P, {haar_ms:.0f}ms)",
                )
                p_onnx = _label_panel(
                    onnx_img,
                    f"{onnx_res['detector_backend']} ({onnx_res['faces_detected']}F/{onnx_res['plates_detected']}P, {onnx_ms:.0f}ms)",
                )
                combo = np.hstack([p_orig, p_haar, p_onnx])
                combo_path = output_dir / f"compare_{img_path.stem}.png"
                ok, encoded = cv2.imencode(".png", combo)
                if ok:
                    encoded.tofile(str(combo_path))

                rows.append(
                    f"| `{img_path.name}` | {haar_res['faces_detected']} / {haar_res['plates_detected']} | {haar_ms:.1f} ms "
                    f"| `{onnx_res['detector_backend']}` | {onnx_res['faces_detected']} / {onnx_res['plates_detected']} | {onnx_ms:.1f} ms |"
                )

        avg_haar = sum(haar_ms_all) / len(haar_ms_all)
        avg_onnx = sum(onnx_ms_all) / len(onnx_ms_all)
        report_path = output_dir / "benchmark_report.md"
        report = (
            "# Privacy Anonymizer Benchmark Report\n\n"
            f"- **Images evaluated:** {len(image_paths)}\n"
            f"- **Avg Haar Cascade CPU latency:** {avg_haar:.1f} ms/image\n"
            f"- **Avg Tier-1 Detector CPU latency:** {avg_onnx:.1f} ms/image\n\n"
            "| Image | Haar (F/P) | Haar Time | Tier-1 Backend | Tier-1 (F/P) | Tier-1 Time |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            + "\n".join(rows)
            + "\n"
        )
        report_path.write_text(report, encoding="utf-8")
        return report_path
    finally:
        if onnx_path is not None:
            settings.PRIVACY_ONNX_MODEL_PATH = prev_onnx_path
            reset_onnx_cache()


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Haar Cascade vs YOLOv8n-ONNX anonymizer.")
    parser.add_argument("--images-dir", required=True, help="Directory with Da Nang street test images")
    parser.add_argument("--output-dir", default="ml/eval_output", help="Output directory for comparisons")
    parser.add_argument("--onnx-path", default=None, help="Optional path to privacy_yolov8n.onnx")
    args = parser.parse_args()

    report = evaluate_directory(
        images_dir=Path(args.images_dir),
        output_dir=Path(args.output_dir),
        onnx_path=Path(args.onnx_path) if args.onnx_path else None,
    )
    print(f"Benchmark saved to {report}")


if __name__ == "__main__":
    main()
