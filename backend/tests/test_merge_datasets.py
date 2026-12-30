import zipfile
import pytest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.merge_datasets import merge_yolo_datasets


def _write_sample(root: Path, split: str, name: str, label_text: str | None) -> None:
    img_dir = root / split / "images"
    lbl_dir = root / split / "labels"
    img_dir.mkdir(parents=True, exist_ok=True)
    lbl_dir.mkdir(parents=True, exist_ok=True)
    (img_dir / f"{name}.jpg").write_bytes(b"\xff\xd8\xff\xe0fakejpeg")
    if label_text is not None:
        (lbl_dir / f"{name}.txt").write_text(label_text, encoding="utf-8")


def test_merge_yolo_datasets_remaps_classes_and_filters_invalid(tmp_path: Path):
    faces_dir = tmp_path / "faces"
    plates_dir = tmp_path / "plates"
    neg_dir = tmp_path / "negatives"
    out_dir = tmp_path / "merged"

    # 5 face samples (using arbitrary source class 3 -> must remap to 0)
    for i in range(5):
        lbl = "3 0.5 0.5 0.2 0.2\nbad_line\n0 1.5 0.5 0.2 0.2\n" if i == 0 else "3 0.4 0.4 0.2 0.3\n"
        _write_sample(faces_dir, "train", f"f{i}", lbl)

    # 5 plate samples (using source class 0 -> must remap to 1)
    for i in range(5):
        _write_sample(plates_dir, "train", f"p{i}", "0 0.6 0.7 0.25 0.12\n")

    # 2 negative background images (empty label files)
    for i in range(2):
        _write_sample(neg_dir, "train", f"n{i}", None)

    stats = merge_yolo_datasets(
        faces_source=faces_dir,
        plates_source=plates_dir,
        negatives_source=neg_dir,
        output_dir=out_dir,
        train_ratio=0.7,
        val_ratio=0.2,
        seed=42,
    )

    assert stats["faces_images"] == 5
    assert stats["plates_images"] == 5
    assert stats["negative_images"] == 2
    assert stats["train_count"] + stats["val_count"] + stats["test_count"] == 12
    assert stats["skipped_label_lines"] == 2

    yaml_text = (out_dir / "data.yaml").read_text(encoding="utf-8")
    assert "0: face" in yaml_text
    assert "1: vn_license_plate" in yaml_text

    # Confirm all remapped labels match source prefix
    for lbl_file in out_dir.rglob("*.txt"):
        content = lbl_file.read_text(encoding="utf-8").strip()
        if lbl_file.stem.startswith("face_"):
            assert content.startswith("0 ")
        elif lbl_file.stem.startswith("plate_"):
            assert content.startswith("1 ")
        elif lbl_file.stem.startswith("neg_"):
            assert content == ""


def test_merge_yolo_datasets_rejects_zip_slip_and_sibling_prefix(tmp_path: Path):
    good_plates = tmp_path / "plates"
    _write_sample(good_plates, "train", "p0", "0 0.5 0.5 0.2 0.2\n")

    for evil_member in ("../escape.txt", "../faces_evil/pwned.txt"):
        evil_zip = tmp_path / f"evil_{abs(hash(evil_member))}.zip"
        with zipfile.ZipFile(evil_zip, "w") as zf:
            zf.writestr(evil_member, "malicious")
        with pytest.raises(ValueError, match="Unsafe zip member path"):
            merge_yolo_datasets(
                faces_source=evil_zip,
                plates_source=good_plates,
                output_dir=tmp_path / f"out_{abs(hash(evil_member))}",
            )


def test_merge_yolo_datasets_refuses_non_empty_output_without_overwrite(tmp_path: Path):
    faces_dir = tmp_path / "faces"
    plates_dir = tmp_path / "plates"
    out_dir = tmp_path / "existing_out"
    out_dir.mkdir()
    (out_dir / "keep.txt").write_text("do not delete", encoding="utf-8")

    _write_sample(faces_dir, "train", "f0", "0 0.5 0.5 0.2 0.2\n")
    _write_sample(plates_dir, "train", "p0", "0 0.5 0.5 0.2 0.2\n")

    with pytest.raises(FileExistsError, match="overwrite=True"):
        merge_yolo_datasets(faces_source=faces_dir, plates_source=plates_dir, output_dir=out_dir)
    assert (out_dir / "keep.txt").exists()

    # Allowed when overwrite=True
    stats = merge_yolo_datasets(
        faces_source=faces_dir,
        plates_source=plates_dir,
        output_dir=out_dir,
        overwrite=True,
    )
    assert stats["faces_images"] == 1
    assert not (out_dir / "keep.txt").exists()
