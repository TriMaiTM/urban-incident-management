#!/usr/bin/env python3
"""Merge face and Vietnam license plate YOLO datasets into a unified 2-class dataset.

Unified class mapping:
  0: face
  1: vn_license_plate

Supports directories or .zip archives in YOLOv8 layout (images/ + labels/ anywhere inside).
"""

from __future__ import annotations

import argparse
import random
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import TypedDict

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


class MergeStats(TypedDict):
    faces_images: int
    plates_images: int
    negative_images: int
    train_count: int
    val_count: int
    test_count: int
    skipped_label_lines: int
    data_yaml: str


def _resolve_source_dir(source: Path, temp_root: Path, tag: str) -> Path:
    """Extract zip archives into temp_root or return directory path directly."""
    if source.is_dir():
        return source
    if source.is_file() and source.suffix.lower() == ".zip":
        dest = temp_root / tag
        dest.mkdir(parents=True, exist_ok=True)
        dest_resolved = dest.resolve()
        with zipfile.ZipFile(source, "r") as zf:
            for member in zf.namelist():
                member_path = (dest_resolved / member).resolve()
                if not member_path.is_relative_to(dest_resolved):
                    raise ValueError(f"Unsafe zip member path detected: {member}")
            zf.extractall(dest_resolved)
        return dest_resolved
    raise FileNotFoundError(f"Dataset source not found (expected directory or .zip): {source}")


def _collect_image_label_pairs(root: Path) -> list[tuple[Path, Path | None]]:
    """Find image files recursively and pair them with matching YOLO .txt label files."""
    # Index all .txt label files by relative stem under labels/ or sibling directories
    label_by_rel: dict[str, Path] = {}
    label_by_stem: dict[str, Path] = {}
    for txt_path in root.rglob("*.txt"):
        name_lower = txt_path.name.lower()
        if name_lower in {"classes.txt", "readme.txt", "notes.txt"}:
            continue
        rel_key = txt_path.relative_to(root).as_posix()
        label_by_rel[rel_key] = txt_path
        label_by_stem.setdefault(txt_path.stem, txt_path)

    pairs: list[tuple[Path, Path | None]] = []
    for img_path in sorted(root.rglob("*")):
        if not img_path.is_file() or img_path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        rel_posix = img_path.relative_to(root).as_posix()
        candidates = [
            rel_posix.replace("/images/", "/labels/", 1),
            rel_posix.replace("images/", "labels/", 1),
            rel_posix,
        ]
        matched_label: Path | None = None
        for cand in candidates:
            cand_txt = str(Path(cand).with_suffix(".txt")).replace("\\", "/")
            if cand_txt in label_by_rel:
                matched_label = label_by_rel[cand_txt]
                break
        if matched_label is None:
            sibling_txt = img_path.with_suffix(".txt")
            if sibling_txt.is_file():
                matched_label = sibling_txt
            else:
                matched_label = label_by_stem.get(img_path.stem)
        pairs.append((img_path, matched_label))
    return pairs


def _remap_label_lines(label_path: Path | None, target_class_id: int) -> tuple[list[str], int]:
    """Remap valid YOLO bbox lines to target_class_id, skipping malformed lines."""
    if label_path is None or not label_path.is_file():
        return [], 0

    valid_lines: list[str] = []
    skipped = 0
    text = label_path.read_text(encoding="utf-8", errors="ignore")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 5:
            skipped += 1
            continue
        try:
            cx, cy, w, h = (float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4]))
        except ValueError:
            skipped += 1
            continue
        if not (0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0 and 0.0 < w <= 1.0 and 0.0 < h <= 1.0):
            skipped += 1
            continue
        valid_lines.append(f"{target_class_id} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}")
    return valid_lines, skipped


def merge_yolo_datasets(
    faces_source: Path | str,
    plates_source: Path | str,
    output_dir: Path | str,
    negatives_source: Path | str | None = None,
    train_ratio: float = 0.8,
    val_ratio: float = 0.1,
    seed: int = 42,
    max_per_source: int | None = None,
    overwrite: bool = False,
) -> MergeStats:
    """Merge face, Vietnam license plate, and optional negative samples into YOLOv8 format."""
    if train_ratio <= 0 or val_ratio < 0 or train_ratio + val_ratio >= 1.0:
        raise ValueError("Invalid split ratios: require train_ratio > 0, val_ratio >= 0, and sum < 1.0")

    out_path = Path(output_dir).resolve()
    if out_path.exists():
        if any(out_path.iterdir()):
            if not overwrite:
                raise FileExistsError(
                    f"Output directory is not empty: {out_path}. Pass overwrite=True (--overwrite) to replace it."
                )
            shutil.rmtree(out_path)
    for split in ("train", "val", "test"):
        (out_path / split / "images").mkdir(parents=True, exist_ok=True)
        (out_path / split / "labels").mkdir(parents=True, exist_ok=True)

    rng = random.Random(seed)
    entries: list[tuple[str, Path, list[str]]] = []
    skipped_total = 0

    with tempfile.TemporaryDirectory(prefix="privacy_merge_") as tmp:
        tmp_root = Path(tmp)
        faces_dir = _resolve_source_dir(Path(faces_source), tmp_root, "faces")
        plates_dir = _resolve_source_dir(Path(plates_source), tmp_root, "plates")

        face_pairs = _collect_image_label_pairs(faces_dir)
        plate_pairs = _collect_image_label_pairs(plates_dir)
        if max_per_source is not None and max_per_source > 0:
            rng.shuffle(face_pairs)
            rng.shuffle(plate_pairs)
            face_pairs = face_pairs[:max_per_source]
            plate_pairs = plate_pairs[:max_per_source]

        faces_kept = 0
        for idx, (img_path, lbl_path) in enumerate(face_pairs):
            lines, skipped = _remap_label_lines(lbl_path, target_class_id=0)
            skipped_total += skipped
            if not lines:
                continue
            entries.append((f"face_{idx:05d}{img_path.suffix.lower()}", img_path, lines))
            faces_kept += 1

        plates_kept = 0
        for idx, (img_path, lbl_path) in enumerate(plate_pairs):
            lines, skipped = _remap_label_lines(lbl_path, target_class_id=1)
            skipped_total += skipped
            if not lines:
                continue
            entries.append((f"plate_{idx:05d}{img_path.suffix.lower()}", img_path, lines))
            plates_kept += 1

        neg_kept = 0
        if negatives_source is not None:
            neg_dir = _resolve_source_dir(Path(negatives_source), tmp_root, "negatives")
            neg_pairs = _collect_image_label_pairs(neg_dir)
            if max_per_source is not None and max_per_source > 0:
                rng.shuffle(neg_pairs)
                neg_pairs = neg_pairs[:max_per_source]
            for idx, (img_path, _) in enumerate(neg_pairs):
                entries.append((f"neg_{idx:05d}{img_path.suffix.lower()}", img_path, []))
                neg_kept += 1

        if not entries:
            raise ValueError("No valid labeled images found in the provided sources.")

        rng.shuffle(entries)
        total = len(entries)
        n_train = max(1, int(round(total * train_ratio)))
        n_val = int(round(total * val_ratio))
        if n_train + n_val >= total:
            n_val = max(0, total - n_train - 1)

        splits = {
            "train": entries[:n_train],
            "val": entries[n_train : n_train + n_val],
            "test": entries[n_train + n_val :],
        }

        for split_name, split_items in splits.items():
            img_dir = out_path / split_name / "images"
            lbl_dir = out_path / split_name / "labels"
            for filename, src_img, lines in split_items:
                shutil.copy2(src_img, img_dir / filename)
                lbl_file = lbl_dir / f"{Path(filename).stem}.txt"
                lbl_file.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    yaml_path = out_path / "data.yaml"
    yaml_content = (
        f"path: {out_path.as_posix()}\n"
        "train: train/images\n"
        "val: val/images\n"
        "test: test/images\n"
        "\n"
        "names:\n"
        "  0: face\n"
        "  1: vn_license_plate\n"
    )
    yaml_path.write_text(yaml_content, encoding="utf-8")

    return {
        "faces_images": faces_kept,
        "plates_images": plates_kept,
        "negative_images": neg_kept,
        "train_count": len(splits["train"]),
        "val_count": len(splits["val"]),
        "test_count": len(splits["test"]),
        "skipped_label_lines": skipped_total,
        "data_yaml": str(yaml_path),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Merge face and Vietnam license plate YOLO datasets into 2 classes (0: face, 1: vn_license_plate)."
    )
    parser.add_argument("--faces", required=True, help="Path to faces YOLO dataset dir or .zip")
    parser.add_argument("--plates", required=True, help="Path to Vietnam license plates YOLO dataset dir or .zip")
    parser.add_argument("--negatives", default=None, help="Optional dir or .zip of background images (empty labels)")
    parser.add_argument("--output", required=True, help="Output merged dataset directory")
    parser.add_argument("--train-ratio", type=float, default=0.8)
    parser.add_argument("--val-ratio", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-per-source", type=int, default=None, help="Optional cap per dataset")
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing a non-empty output directory")
    return parser


def main() -> None:
    args = _build_parser().parse_args()
    stats = merge_yolo_datasets(
        faces_source=args.faces,
        plates_source=args.plates,
        output_dir=args.output,
        negatives_source=args.negatives,
        train_ratio=args.train_ratio,
        val_ratio=args.val_ratio,
        seed=args.seed,
        max_per_source=args.max_per_source,
        overwrite=args.overwrite,
    )
    print("Merge completed:")
    for key, value in stats.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
