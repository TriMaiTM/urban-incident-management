# Hướng dẫn Train & Tích hợp YOLOv8n-ONNX (Gói 4)

Bộ công cụ trong `ml/` giúp tự huấn luyện model **YOLOv8n-ONNX** nhận diện **2 nhãn** tuân thủ Nghị định 13/2023/NĐ-CP:
- `0: face` — khuôn mặt người
- `1: vn_license_plate` — biển số xe máy 2 dòng & ô tô Việt Nam

Backend chạy **CPU thuần qua `cv2.dnn.readNetFromONNX`** (có sẵn trong OpenCV, không cần cài PyTorch/Ultralytics vào Docker). Nếu chưa có file `.onnx`, backend tự động fallback về Haar Cascade.

## Quy trình 4 bước (Google Colab GPU T4 miễn phí)

1. **Chuẩn bị 2 file `.zip` trên Google Drive (`MyDrive/datn_privacy/`):**
   - `faces.zip`: dataset khuôn mặt định dạng YOLOv8 (WIDER FACE / Face Detection trên Roboflow Universe hoặc Kaggle, ~1.500–2.000 ảnh).
   - `vn_plates.zip`: dataset biển số xe Việt Nam định dạng YOLOv8 (~1.500–2.500 ảnh, có xe máy 2 dòng & ô tô).
   - *(Tùy chọn)* `negatives.zip`: 100–200 ảnh đường phố không có mặt/biển số để giảm báo nhầm.
2. **Mở [train_privacy_yolo.ipynb](train_privacy_yolo.ipynb) trên Google Colab:**
   - Chọn **Runtime → Change runtime type → T4 GPU**.
   - Bấm **Runtime → Run all** (~20–30 phút).
3. **Thu kết quả từ `MyDrive/datn_privacy/output_yolov8n/`:**
   - `privacy_yolov8n.onnx` (~12 MB) — chép vào `backend/models/privacy_yolov8n.onnx`.
   - `results.png`, `confusion_matrix.png`, `PR_curve.png`, `metrics_summary.json` — dùng cho phụ lục & slide bảo vệ.
4. **Kích hoạt & đo kiểm trên máy:**
   ```powershell
   docker compose restart backend
   py ml/evaluate_privacy.py --images-dir path/to/danang_test_images --output-dir ml/eval_output
   ```
   Kiểm tra bảng `ml/eval_output/benchmark_report.md` và ảnh so sánh `compare_*.png` (Original | Haar | YOLOv8n-ONNX).

## Chạy gộp dataset local (tùy chọn)
```powershell
py ml/merge_datasets.py --faces faces.zip --plates vn_plates.zip --output ml/merged_dataset
```
