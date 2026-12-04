# Tổng hợp Câu hỏi & Định hướng Bảo vệ Đồ án Tốt nghiệp (DATN)

---

## 1. Đề tài này là gì, để làm gì, có bao nhiêu vai trò chính?

- **Đề tài là gì:** Nền tảng tiếp nhận, phân loại và điều phối xử lý sự cố hạ tầng đô thị tích hợp Trí tuệ nhân tạo (AI) và Hệ thống thông tin địa lý (PostGIS) cho thành phố Đà Nẵng.
- **Để làm gì:** Số hóa và tự động hóa khép kín quy trình xử lý sự cố ngoài thực địa — từ lúc người dân chụp ảnh gửi phản ánh -> kiểm tra hợp lệ vùng địa lý & chống trùng lặp bán kính 50m -> AI phân loại & gợi ý phương án -> kỹ thuật viên dẫn đường xử lý -> điều phối viên nghiệm thu -> công dân đánh giá xác nhận (vòng đời 9 trạng thái), đồng thời bảo vệ dữ liệu cá nhân (khuôn mặt, biển số xe, SĐT) theo **Nghị định 13/2023/NĐ-CP**.
- **Có 4 vai trò chính trong hệ thống:**
  1. **Công dân (`CITIZEN`):** Gửi phản ánh bằng ảnh thực tế + GPS, bấm _"Tôi cũng gặp"_ để cộng dồn mức độ ảnh hưởng, tra cứu tiến độ thời gian thực và đánh giá/khiếu nại kết quả xử lý.
  2. **Điều phối viên IOC (`DISPATCHER`):** Theo dõi hàng đợi sự cố, duyệt hoặc chỉnh sửa gợi ý phân loại của AI, gộp các phiếu trùng lặp, giao việc cho đơn vị/kỹ thuật viên, và kiểm duyệt ảnh Trước/Sau để nghiệm thu.
  3. **Kỹ thuật viên hiện trường (`TECHNICIAN`):** Nhận nhiệm vụ, xem chỉ đường thực tế đến hiện trường (OSRM), kiểm tra/tinh chỉnh tay danh sách vật tư và các bước thi công do AI đề xuất, sau đó chụp ảnh minh chứng GPS để gửi biên bản nghiệm thu.
  4. **Quản trị viên (`ADMIN`):** Quản lý tài khoản & phân quyền, vẽ và bật/tắt ranh giới vùng tiếp nhận 7 quận/huyện Đà Nẵng trên PostGIS, cấu hình danh mục sự cố/đơn vị, theo dõi nhật ký kiểm toán (`Audit Log`) và cấu hình hệ thống.

---

## 2. Có bao nhiêu loại sự cố để phân loại, và giai đoạn train model phân loại trên tập dữ liệu như thế nào?

- **Số loại sự cố cần phân loại:** Hệ thống phân loại theo **6 danh mục sự cố (`category_code`)** và **4 mức độ ưu tiên (`priority`: `LOW`, `NORMAL`, `HIGH`, `EMERGENCY`)**:
  1. `ROAD_DAMAGE`: Hư hỏng mặt đường (ổ gà, sụt lún, nứt đường, hỏng nắp hố ga).
  2. `FLOODING`: Ngập úng cục bộ, nghẹt/trào cống thoát nước.
  3. `FALLEN_TREE`: Cây xanh ngã đổ, cành lớn gãy chắn đường.
  4. `GARBAGE`: Rác thải tồn đọng, bãi rác tự phát, xà bần.
  5. `STREETLIGHT`: Đèn đường tắt/hỏng, trụ đèn nghiêng, chập điện chiếu sáng.
  6. `OTHER`: Sự cố đô thị khác hoặc ảnh không rõ/không thuộc 5 nhóm trên.

- **Cách tổ chức tập dữ liệu khi tự train model (Multi-Task Vision Classifier):**
  - **Nguồn dữ liệu:** Kết hợp các bộ dataset công khai (như RDD2022 cho mặt đường hư hỏng, FloodNet cho ngập lụt, TACO cho rác thải, Kaggle/Roboflow cho cây đổ & đèn đường) cùng ảnh hiện trường thực tế tại Đà Nẵng.
  - **Quy mô & Cấu trúc nhãn:** Khuyến nghị **300–500 ảnh/lớp** (tổng khoảng **1.800–3.000 ảnh**), lưu nhãn trong `metadata.csv` gồm: đường dẫn ảnh, `category_code` (6 lớp) và `priority` (4 mức).
  - **Tiền xử lý & Chia tập:** Lọc ảnh trùng/hỏng, chia theo tỷ lệ phân tầng **70% Train / 15% Validation / 15% Test**, áp dụng tăng cường dữ liệu (`Albumentations`: mưa, ban đêm, rung tay, nén ảnh) rồi train mô hình nhẹ (`ConvNeXt-Tiny` / `EfficientNetV2-S` / `MobileNetV3`) bằng PyTorch và xuất sang **ONNX** để chạy nhanh trên CPU.
  - _(Mở rộng cho Nghị định 13)_: Có thể train thêm **YOLOv8n** (2 lớp `face`, `vn_license_plate`) trên bộ ảnh khuôn mặt + biển số xe Việt Nam để thay thế OpenCV Haar Cascade hiện tại.

---

## 3. AI đóng vai trò gì, ở đâu trong hệ thống này, và sau này có mở rộng thêm được không?

### Vai trò & vị trí AI trong hệ thống hiện tại

1. **Phân tích ảnh trước khi gửi (`POST /api/v1/incidents/analyze-image`):** Tự động nhận diện ảnh hiện trường -> gợi ý loại sự cố, mức độ ưu tiên, đơn vị phụ trách, cảnh báo nguy cơ an toàn và điền sẵn mô tả tiếng Việt để công dân kiểm duyệt trước khi gửi.
2. **Tự động phân loại & điều phối chạy nền (`process_incident_ai_triage`):** Khi người dân tạo phiếu, backend tự động gọi Vision AI đánh giá, lưu JSON gốc (`ai_classification_raw`), tính hạn SLA và chuyển trạng thái `SUBMITTED -> TRIAGED` cho IOC.
3. **Đề xuất biện pháp & vật tư cho Kỹ thuật viên (`repair_steps`, `repair_materials`):** Vision AI gợi ý sẵn quy trình xử lý và vật tư tiêu hao ước tính theo từng bức ảnh; kỹ thuật viên có thể tick, chỉnh sửa hoặc thêm/bớt trước khi đưa vào biên bản nghiệm thu.
4. **Ẩn danh quyền riêng tư NĐ13 (`anonymizer.py`):** Tự động nhận diện và làm mờ khuôn mặt, biển số xe trước khi gửi ảnh đi phân tích và trước khi lưu ảnh công khai (`BEFORE_ANONYMIZED`, `AFTER_PROOF`).

### Hướng mở rộng AI sau này

- **Kiến trúc Hybrid (`local_onnx` + `deepseek`):** Model ONNX tự train đóng vai trò bộ phân loại chính chạy tại chỗ (chi phí \$0, ~30–60ms, không phụ thuộc mạng); chỉ gọi API ngoài thẩm định lại khi độ tin cậy thấp (`confidence < 0.70`).
- **Nâng cấp làm mờ NĐ13 bằng YOLOv8n ONNX:** Nhận diện chính xác biển số xe máy/ô tô 2 dòng Việt Nam và khuôn mặt góc nghiêng.
- **Chống trùng lặp đa phương thức (`pgvector` + PostGIS):** Kết hợp bán kính 50m (`ST_DWithin`) với vector đặc trưng ảnh + ngữ nghĩa văn bản để không gộp nhầm 2 sự cố khác loại nằm cạnh nhau.
- **Đối soát ảnh nghiệm thu Trước/Sau tự động:** AI so sánh ảnh `Trước` và ảnh `Sau` để đánh giá hiện trường đã được khắc phục thật sự hay chưa, hỗ trợ IOC duyệt nhanh.
- **Phân tích & dự báo điểm nóng:** Dự báo khu vực có nguy cơ ngập úng hoặc quá tải SLA theo lịch sử dữ liệu và thời tiết.

---

## 4. Lộ trình kế tiếp của dự án và tiến độ hiện tại tới mục tiêu bảo vệ ĐATN

### Tiến độ hiện tại: **~82% – 85%** so với mục tiêu bảo vệ xuất sắc

- **Phần đã hoàn thành (~85%):**
  - Toàn bộ hệ thống ứng dụng End-to-End đã vận hành bằng dữ liệu thật (không còn mock): Backend FastAPI + PostgreSQL/PostGIS 7 quận/huyện, máy trạng thái 9 bước, phân quyền 4 vai trò, GIS Polygon Studio tự vẽ ranh giới, Geocoding thực tế, OSRM chỉ đường cho KTV, Vision AI API thật (phân loại + gợi ý biện pháp/vật tư + audit tay), và 34 màn hình Next.js + bộ test backend tự động.

- **~15% – 18% còn lại & Lộ trình kế tiếp tới ngày bảo vệ:**
  1. **Giai đoạn 1 — Tự huấn luyện & tích hợp Model AI (`~8%`, điểm nhấn học thuật với Hội đồng):**
     - Thu thập và chuẩn hóa tập dữ liệu 6 lớp sự cố (+ dataset biển số/khuôn mặt NĐ13 nếu làm thêm YOLOv8n).
     - Train model trên Colab/Kaggle GPU, xuất file `.onnx`, tích hợp vào backend theo chế độ `hybrid` (`local_onnx` + API dự phòng) theo hướng dẫn trong [custom-ai-model-training-and-handoff.md](file:///d:/HK10/DATN/docs/research/custom-ai-model-training-and-handoff.md).
     - Xuất đầy đủ số liệu thực nghiệm (Macro-F1, Confusion Matrix, Latency CPU vs API) cho chương Đánh giá trong báo cáo.
  2. **Giai đoạn 2 — Hoàn thiện tích hợp & Kiểm thử toàn trình (`~4%`):**
     - Merge nhánh `feat/technician-ai-plan-and-routing` về `main` và kiểm thử Docker Compose sạch trên máy demo.
     - Chạy kiểm thử toàn bộ luồng 4 vai trò (`CITIZEN -> DISPATCHER -> TECHNICIAN -> DISPATCHER -> CITIZEN`) với dữ liệu sạch chuẩn bị sẵn cho ngày bảo vệ.
  3. **Giai đoạn 3 — Thuyết minh Báo cáo, Slide & Kịch bản Demo (`~4%`):**
     - Hoàn tất quyển báo cáo ĐATN (Kiến trúc hệ thống, GIS PostGIS, Máy trạng thái 9 bước, Bảo mật NĐ13, Chương Thực nghiệm AI).
     - Chuẩn bị slide ngắn gọn, video quay dự phòng và bộ 5–6 ảnh hiện trường mẫu (ổ gà, ngập lụt, cây đổ, rác thải, đèn đường) để demo mượt trong 5–7 phút trước Hội đồng.
