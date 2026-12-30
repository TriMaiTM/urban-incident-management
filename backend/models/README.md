# Privacy Anonymization Models (`backend/models/`)

Place your trained ONNX model file here to activate **Tier-1 YOLOv8n-ONNX** local face & Vietnam license plate blurring in `app/services/anonymizer.py`:

```
backend/models/privacy_yolov8n.onnx
```

- **Classes:** `0: face`, `1: vn_license_plate`
- **Export format:** ONNX (`imgsz=640`, `opset=12`, `simplify=True`)
- **Runtime:** Pure `cv2.dnn.readNetFromONNX` (no PyTorch/Ultralytics needed inside Docker)
- **Fallback:** When `privacy_yolov8n.onnx` is missing or fails to load, the backend automatically falls back to OpenCV Haar Cascade.
- **Docker:** The `./backend:/app` bind mount in `docker-compose.yml` exposes this folder at `/app/models/`. After copying the `.onnx` file, run `docker compose restart backend` to verify immediately.

See [`../../ml/README.md`](../../ml/README.md) for the Google Colab training guide.
