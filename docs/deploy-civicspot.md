# Hướng Dẫn Deploy Production — `civicspot.cloud` (Phương Án A: Vercel + VPS NAT + Cloudflare Tunnel)

## Kiến trúc tổng quan
- **Frontend (`https://civicspot.cloud`):** Deploy trên **Vercel (Miễn phí)** từ nhánh `main` của GitHub (`Root Directory: frontend`).
- **Backend + PostGIS (`https://api.civicspot.cloud`):** Chạy bằng [`docker-compose.prod.yml`](../docker-compose.prod.yml) trên **VPS ZerkCloud Essential E1** (Ubuntu 24.04, 2 vCPU, 1.71 GB RAM, NAT IP).
- **HTTPS & Định tuyến:** **Cloudflare Tunnel (`cloudflared`)** nối trực tiếp từ VPS ra Cloudflare Edge — có HTTPS cổng `443` tự động, không cần mở port NAT `25672`/`26028`.

---

## Bước 1 — Chuyển DNS `civicspot.cloud` sang Cloudflare (5 phút)

1. Đăng ký/đăng nhập [Cloudflare Dashboard](https://dash.cloudflare.com/) (gói **Free**).
2. Chọn **Add a domain** → nhập `civicspot.cloud` → chọn gói **Free**.
3. Cloudflare sẽ cấp cho bạn **2 Nameserver** (dạng `xxx.ns.cloudflare.com` và `yyy.ns.cloudflare.com`).
4. Quay lại trang quản lý tên miền `civicspot.cloud` → bấm **Cập nhật DNS** → thay 2 nameserver cũ (`hoian.vclouddns.com`, `danang.vclouddns.com`) bằng 2 nameserver của Cloudflare → Lưu.
5. Chờ 5–15 phút để Cloudflare báo trạng thái **Active**.
6. Vào mục **SSL/TLS → Overview** trên Cloudflare → chọn chế độ **Full**.

---

## Bước 2 — Thiết lập VPS ZerkCloud (Ubuntu 24.04)

Kết nối SSH vào VPS:
```bash
ssh root@103.127.196.145 -p 25324
```

### 2.1. Tạo Swap 2GB (bắt buộc để VPS 1.71 GB RAM không bao giờ bị OOM)
```bash
fallocate -l 2G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
free -h
```

### 2.2. Cài đặt Docker Engine & Docker Compose Plugin
```bash
apt update && apt install -y ca-certificates curl git
curl -fsSL https://get.docker.com | sh
docker --version && docker compose version
```

### 2.3. Clone mã nguồn & tạo Cloudflare Tunnel bằng CLI (Miễn phí 100%, KHÔNG cần thẻ thanh toán)
```bash
git clone https://github.com/TriMaiTM/urban-incident-management.git /opt/civicspot
cd /opt/civicspot
mkdir -p /opt/civicspot/cloudflared && chmod 777 /opt/civicspot/cloudflared

# 1. Đăng nhập Cloudflare (mở link hiện ra trên trình duyệt, chọn civicspot.cloud -> Authorize)
docker run -it --rm -v /opt/civicspot/cloudflared:/home/nonroot/.cloudflared cloudflare/cloudflared:latest tunnel login

# 2. Tạo tunnel và ghi lại Tunnel ID
docker run --rm -v /opt/civicspot/cloudflared:/home/nonroot/.cloudflared cloudflare/cloudflared:latest tunnel create civicspot-vps

# 3. Gắn tự động DNS api.civicspot.cloud vào tunnel
docker run --rm -v /opt/civicspot/cloudflared:/home/nonroot/.cloudflared cloudflare/cloudflared:latest tunnel route dns civicspot-vps api.civicspot.cloud

# 4. Tạo file cấu hình cloudflared/config.yml (tự lấy file .json vừa sinh)
CRED_FILE=$(basename $(ls /opt/civicspot/cloudflared/*.json | head -n 1))
cat << EOF > /opt/civicspot/cloudflared/config.yml
tunnel: civicspot-vps
credentials-file: /etc/cloudflared/${CRED_FILE}

ingress:
  - hostname: api.civicspot.cloud
    service: http://backend:8000
  - service: http_status:404
EOF
cat /opt/civicspot/cloudflared/config.yml
```

### 2.4. Cấu hình `backend/.env` Production
```bash
cp backend/.env.example backend/.env
openssl rand -hex 32
nano backend/.env
```
Sửa các giá trị production trong `backend/.env`:
- `APP_ENV=production`, `DEBUG=False`
- `SECRET_KEY` (chuỗi vừa sinh)
- `POSTGRES_SERVER=db`, `POSTGRES_PASSWORD` (mật khẩu mạnh)
- `GEMINI_API_KEY`, `GOONG_API_KEY`, `GOONG_MAPTILES_KEY`
- `CORS_ORIGINS=https://civicspot.cloud,https://www.civicspot.cloud`

### 2.5. Khởi chạy Production Stack & Khởi tạo Database
```bash
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec backend python scripts/init_db.py
docker compose -f docker-compose.prod.yml exec backend python scripts/seed_data.py
```
*(Nếu muốn có sẵn dữ liệu demo đủ 9 trạng thái sự cố: chạy thêm `docker compose -f docker-compose.prod.yml exec backend python scripts/seed_demo.py`).*

### 2.6. Kiểm tra Backend online
```bash
curl -s https://api.civicspot.cloud/api/v1/ping
# Kỳ vọng: {"message":"pong","service":"api_v1"}
```

---

## Bước 4 — Deploy Frontend lên Vercel (`https://civicspot.cloud`)

1. Đăng nhập [Vercel](https://vercel.com/) bằng GitHub → **Add New… → Project** → chọn repo `urban-incident-management`.
2. Cấu hình:
   - **Framework Preset:** Next.js
   - **Root Directory:** bấm Edit → chọn **`frontend`**
3. Mở **Environment Variables** và thêm:
   - `NEXT_PUBLIC_API_URL` = `https://api.civicspot.cloud`
   - `NEXT_PUBLIC_GOONG_MAPTILES_KEY` = `<Goong MapTiles Key của bạn>`
   - `NEXT_PUBLIC_GOONG_API_KEY` = `<Goong API Key của bạn>`
   - `NEXT_PUBLIC_MAP_STYLE_TYPE` = `vector`
4. Bấm **Deploy** (~1 phút).
5. Vào **Project Settings → Domains** → nhập `civicspot.cloud` → Vercel sẽ đưa 1 bản ghi **A (`76.76.21.21`)** hoặc **CNAME**.
6. Vào **Cloudflare DNS → Records**, thêm bản ghi Vercel yêu cầu (nhớ tắt đám mây cam thành **DNS only / Grey cloud** cho bản ghi trỏ sang Vercel để tránh vòng lặp SSL).

---

## Bước 5 — Cập nhật code & Backup tự động trên VPS

### Cập nhật Backend khi có commit mới trên GitHub
```bash
cd /opt/civicspot
git pull origin main
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec backend python scripts/init_db.py
```

### Cấu hình Backup PostgreSQL tự động 02:00 sáng mỗi ngày (giữ 7 ngày)
```bash
mkdir -p /opt/backups
cat << 'EOF' > /opt/backups/backup_db.sh
#!/bin/bash
set -e
source /opt/civicspot/backend/.env
DATE=$(date +%F_%H%M)
docker exec civicspot_db pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" | gzip > "/opt/backups/db_${DATE}.sql.gz"
find /opt/backups -name "db_*.sql.gz" -mtime +7 -delete
EOF
chmod +x /opt/backups/backup_db.sh
(crontab -l 2>/dev/null; echo "0 2 * * * /opt/backups/backup_db.sh") | crontab -
```

### Cấu hình Facebook Messenger Webhook (nếu dùng Bot)
- **Callback URL:** `https://api.civicspot.cloud/api/v1/webhooks/facebook`
- **Verify Token:** trùng khớp với `FACEBOOK_VERIFY_TOKEN` trong `backend/.env`.

---

## Bước 6 — Tự động Deploy (CI/CD) bằng GitHub Actions

File workflow đã tạo sẵn tại [`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml):
- Tự nhận diện thư mục thay đổi: sửa `backend/` chỉ deploy VPS, sửa `frontend/` chỉ deploy Vercel, sửa cả hai thì chạy song song.
- Hỗ trợ bấm deploy thủ công trong tab **Actions → Auto Deploy → Run workflow**.

### Thêm 7 Secrets vào GitHub (`Settings → Secrets and variables → Actions → New repository secret`)

| Secret Name | Cách lấy |
| :--- | :--- |
| `VPS_HOST` | `103.127.196.145` |
| `VPS_PORT` | `25324` |
| `VPS_USER` | `root` |
| `VPS_SSH_KEY` | Tạo cặp khóa SSH chuyên dùng cho CI trên VPS (xem lệnh bên dưới), copy toàn bộ **Private Key** |
| `VERCEL_TOKEN` | Vercel → **Account Settings → Tokens → Create Token** |
| `VERCEL_ORG_ID` | Trong Vercel Team/Account Settings (ID dạng `team_...` hoặc xem trong `.vercel/project.json`) |
| `VERCEL_PROJECT_ID` | Trong Vercel Project → **Settings → General → Project ID** (`prj_...`) |

### Lệnh tạo SSH Deploy Key trên VPS (chạy 1 lần)
```bash
ssh-keygen -t ed25519 -C "github-actions-civicspot" -f ~/.ssh/gha_deploy -N ""
cat ~/.ssh/gha_deploy.pub >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
cat ~/.ssh/gha_deploy
```
*(Copy toàn bộ output từ `-----BEGIN OPENSSH PRIVATE KEY-----` đến `-----END OPENSSH PRIVATE KEY-----` dán vào secret `VPS_SSH_KEY`).*

---

## Checklist Kiểm Tra Sau Khi Lên Sóng
- [ ] `https://api.civicspot.cloud/api/v1/ping` trả `200 OK`
- [ ] `https://civicspot.cloud` mở trên điện thoại 4G: bản đồ Goong rõ nét, xin quyền GPS & Camera hoạt động qua HTTPS
- [ ] Upload ảnh tại `https://civicspot.cloud/report`: Gemini Vision phân loại đúng, làm mờ NĐ13 hiển thị đúng
- [ ] `https://civicspot.cloud/admin/integrations`: AI Vision và PostGIS báo **Hoạt động**
- [ ] Kiểm tra RAM VPS bằng `free -h` và `docker stats --no-stream`
