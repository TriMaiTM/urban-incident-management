# Package 4 Plan: Tier-1 YOLOv8n-ONNX Privacy Anonymizer & Colab Training Toolkit

## Goal
Integrate a zero-extra-dependency **YOLOv8n-ONNX** (`cv2.dnn`) Tier-1 privacy detector (`0: face`, `1: vn_license_plate`) in `backend/app/services/anonymizer.py` with seamless fallback to Haar Cascade when the `.onnx` model is absent or fails, and provide a complete Google Colab training, dataset-merging, and local CPU benchmarking toolkit under `ml/`.

## Scope
- **Step 4.0 — Branch & Plan:** Branch `feat/package-4-yolov8n-onnx-privacy` from `feat/package-3-ioc-tech-admin`.
- **Step 4.1 — Backend Config & ONNX Inference:** `config.py`, `backend/.env.example`, `backend/models/README.md`, `backend/app/services/anonymizer.py`.
- **Step 4.2 — Training & Eval Toolkit (`ml/`):** `ml/merge_datasets.py`, `ml/train_privacy_yolo.ipynb`, `ml/evaluate_privacy.py`, `ml/README.md`.
- **Step 4.3 — Unit Tests:** `backend/tests/test_anonymizer.py`, `backend/tests/test_merge_datasets.py`.
- **Step 4.4 — Verification, Reviewer Gate & Commit:** `compileall`, notebook JSON validation, full `pytest` suite (excluding live E2E DB test), independent `reviewer` subagent `STATUS: PASS`, commit on `feat/package-4-yolov8n-onnx-privacy`.

## Non-Goals (Strictly Off-Limits)
- Frontend / DB schema / API routes (untouched).
- Adding PyTorch / Ultralytics to `backend/requirements.txt` or Docker image (CPU inference runs solely via existing `opencv-python-headless` `cv2.dnn`).
- Committing large binary `.onnx` weights or raw image datasets to Git.
- Untracked thesis artifacts (`docs/report/*`, `Diagram.mdj`, `Diagram_EN.mdj`).

## Allowed Files
- `docs/plans/package-4-yolov8n-onnx-privacy.md`
- `backend/app/core/config.py`
- `backend/.env.example`
- `backend/models/README.md`
- `backend/app/services/anonymizer.py`
- `ml/merge_datasets.py`
- `ml/train_privacy_yolo.ipynb`
- `ml/evaluate_privacy.py`
- `ml/README.md`
- `backend/tests/test_anonymizer.py`
- `backend/tests/test_merge_datasets.py`

## Steps
- [x] **Step 4.0:** Create branch `feat/package-4-yolov8n-onnx-privacy` and plan file.
- [x] **Step 4.1:** Add ONNX config settings, `backend/models/README.md`, and Tier-1 `cv2.dnn` YOLOv8n-ONNX detector with Haar fallback in `anonymizer.py`.
- [x] **Step 4.2:** Create `ml/merge_datasets.py`, `ml/train_privacy_yolo.ipynb`, `ml/evaluate_privacy.py`, and `ml/README.md`.
- [x] **Step 4.3:** Add unit tests in `backend/tests/test_anonymizer.py` and `backend/tests/test_merge_datasets.py`.
- [x] **Step 4.4:** Verify (`compileall`, notebook validation, `pytest`), pass independent `reviewer` subagent (`STATUS: PASS`), commit on `feat/package-4-yolov8n-onnx-privacy`.

## Handoff
- **Done:** Full Tier-1 YOLOv8n-ONNX (`cv2.dnn`) local privacy anonymizer + Google Colab training, merge, and CPU benchmark toolkit (`reviewer` re-audit: `STATUS: PASS`).
- **Checks:** `py -m compileall -q backend/app backend/tests ml` (exit 0), notebook JSON check (`Notebook OK: 8 cells`), `cv2.dnn.readNetFromONNX(bytes)` confirmed on OpenCV 4.13.0, `py -m pytest --ignore=tests/test_e2e_lifecycle_db.py -q` (**646 passed, 0 failed**).
- **Next user action:** Upload `faces.zip` and `vn_plates.zip` to Google Drive `MyDrive/datn_privacy/`, run `ml/train_privacy_yolo.ipynb` on Colab T4 GPU, copy `privacy_yolov8n.onnx` to `backend/models/privacy_yolov8n.onnx`, restart backend, and run `py ml/evaluate_privacy.py`.
- **Follow-up:** Consider adding `*.onnx` to `.gitignore` before saving weights locally so large binaries are never committed.

## Verification Commands
```powershell
py -m compileall -q backend/app backend/tests ml
py -c "import json; nb=json.load(open('ml/train_privacy_yolo.ipynb', encoding='utf-8')); assert nb['nbformat']==4 and len(nb['cells'])>=6; print('Notebook OK:', len(nb['cells']), 'cells')"
Set-Location d:\HK10\DATN\backend
py -m pytest --ignore=tests/test_e2e_lifecycle_db.py -q
```

## Risks
- `cv2.dnn.NMSBoxes` returns different shapes across OpenCV 4.x builds (handle 1D, 2D, and empty tuple cleanly).
- Relative `PRIVACY_ONNX_MODEL_PATH` must work whether launched from `backend/` or repo root.
