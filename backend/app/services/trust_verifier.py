"""Multi-layer Reporter Trust Score & Evidence Authenticity Verification (EXIF, Image Hash, History, AI)."""

from __future__ import annotations

import hashlib
import io
import math
from datetime import datetime, timedelta, timezone
from typing import Literal, TypedDict

from PIL import ExifTags, Image

try:
    from zoneinfo import ZoneInfo

    _VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
except Exception:
    _VN_TZ = timezone(timedelta(hours=7))


class ExifEvidenceMeta(TypedDict):
    has_exif: bool
    captured_at: str | None
    image_age_hours: float | None
    exif_latitude: float | None
    exif_longitude: float | None
    exif_gps_distance_m: int | None
    camera_model: str | None


class TrustEvaluationResult(TypedDict):
    trust_score: int
    trust_level: Literal["HIGH", "MEDIUM", "LOW"]
    reporter_total_reports: int
    reporter_verified_reports: int
    reporter_rejected_reports: int
    duplicate_image_ticket: str | None
    exif_has_gps: bool
    exif_gps_distance_m: int | None
    exif_captured_at: str | None
    is_authentic_scene: bool | None
    flags: list[str]
    positives: list[str]


def compute_image_sha256(image_bytes: bytes) -> str:
    """Return hex SHA-256 fingerprint of uploaded image bytes for reuse detection."""
    return hashlib.sha256(image_bytes).hexdigest()


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return int(round(2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))))


def _dms_to_decimal(dms: object, ref: object) -> float | None:
    if not isinstance(dms, (list, tuple)) or len(dms) != 3:
        return None
    try:
        deg = float(dms[0])
        minutes = float(dms[1])
        seconds = float(dms[2])
        val = deg + minutes / 60.0 + seconds / 3600.0
        if str(ref).strip().upper() in ("S", "W"):
            val = -val
        return round(val, 6)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def extract_exif_metadata(
    image_bytes: bytes,
    reported_lat: float | None = None,
    reported_lon: float | None = None,
    now: datetime | None = None,
) -> ExifEvidenceMeta:
    """Safely extract EXIF capture time, camera model, and GPS coordinates from an image."""
    empty: ExifEvidenceMeta = {
        "has_exif": False,
        "captured_at": None,
        "image_age_hours": None,
        "exif_latitude": None,
        "exif_longitude": None,
        "exif_gps_distance_m": None,
        "camera_model": None,
    }
    if not image_bytes:
        return empty

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            exif = img.getexif()
            if not exif:
                return empty

            tag_map = {ExifTags.TAGS.get(k, str(k)): v for k, v in exif.items()}
            # Check Exif SubIFD (0x8769) for DateTimeOriginal
            try:
                sub_ifd = exif.get_ifd(0x8769)
                for k, v in sub_ifd.items():
                    tag_map[ExifTags.TAGS.get(k, str(k))] = v
            except Exception:
                pass

            captured_raw = tag_map.get("DateTimeOriginal") or tag_map.get("DateTime")
            captured_iso: str | None = None
            age_hours: float | None = None
            if captured_raw:
                try:
                    dt = datetime.strptime(str(captured_raw).strip(), "%Y:%m:%d %H:%M:%S")
                    # Smartphones in Vietnam write naive EXIF timestamps in local UTC+7
                    dt = dt.replace(tzinfo=_VN_TZ).astimezone(timezone.utc)
                    captured_iso = dt.isoformat()
                    ref_now = now or datetime.now(timezone.utc)
                    age_hours = round(max(0.0, (ref_now - dt).total_seconds() / 3600.0), 1)
                except ValueError:
                    captured_iso = str(captured_raw).strip()

            camera_make = str(tag_map.get("Make") or "").strip()
            camera_model_raw = str(tag_map.get("Model") or "").strip()
            camera_model = f"{camera_make} {camera_model_raw}".strip() or None

            exif_lat: float | None = None
            exif_lon: float | None = None
            try:
                gps_ifd = exif.get_ifd(0x8825)
                if gps_ifd:
                    gps_tags = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_ifd.items()}
                    exif_lat = _dms_to_decimal(gps_tags.get("GPSLatitude"), gps_tags.get("GPSLatitudeRef"))
                    exif_lon = _dms_to_decimal(gps_tags.get("GPSLongitude"), gps_tags.get("GPSLongitudeRef"))
            except Exception:
                pass

            gps_dist: int | None = None
            if (
                exif_lat is not None
                and exif_lon is not None
                and reported_lat is not None
                and reported_lon is not None
            ):
                gps_dist = _haversine_meters(exif_lat, exif_lon, reported_lat, reported_lon)

            return {
                "has_exif": True,
                "captured_at": captured_iso,
                "image_age_hours": age_hours,
                "exif_latitude": exif_lat,
                "exif_longitude": exif_lon,
                "exif_gps_distance_m": gps_dist,
                "camera_model": camera_model,
            }
    except Exception:
        return empty


def evaluate_incident_trust(
    *,
    reporter_total_reports: int,
    reporter_verified_reports: int,
    reporter_rejected_reports: int,
    duplicate_count: int,
    exif_meta: dict[str, object] | None = None,
    duplicate_image_ticket: str | None = None,
    is_authentic_scene: bool | None = None,
    authenticity_note: str | None = None,
) -> TrustEvaluationResult:
    """Compute a 0..100 trust score with human-readable Vietnamese flags and positive signals."""
    score = 60
    flags: list[str] = []
    positives: list[str] = []

    # 1. Reporter historical reputation
    if reporter_verified_reports > 0:
        bonus = min(20, reporter_verified_reports * 5)
        score += bonus
        positives.append(
            f"Lịch sử tốt: {reporter_verified_reports}/{max(reporter_total_reports, reporter_verified_reports)} phản ánh trước đã xác thực"
        )
    if reporter_rejected_reports > 0:
        penalty = min(45, reporter_rejected_reports * 15)
        score -= penalty
        flags.append(f"Người gửi từng có {reporter_rejected_reports} phản ánh bị từ chối")

    # 2. Crowd verification (+1 confirmations within 50m)
    if duplicate_count > 0:
        score += min(15, duplicate_count * 5)
        positives.append(f"Có thêm {duplicate_count} người dân cùng xác nhận tại hiện trường")

    # 3. Duplicate image reuse check
    if duplicate_image_ticket:
        score -= 35
        flags.append(f"Phát hiện ảnh trùng lặp đã từng gửi ở phiếu {duplicate_image_ticket}")

    # 4. EXIF metadata checks (GPS & capture age)
    exif_has_gps = False
    exif_dist: int | None = None
    exif_captured_at: str | None = None
    if isinstance(exif_meta, dict):
        raw_dist = exif_meta.get("exif_gps_distance_m")
        if isinstance(raw_dist, (int, float)):
            exif_has_gps = True
            exif_dist = int(raw_dist)
            if exif_dist <= 150:
                score += 10
                positives.append(f"GPS ảnh gốc EXIF khớp hiện trường (lệch {exif_dist}m)")
            elif exif_dist > 500:
                score -= 20
                flags.append(f"GPS ảnh gốc EXIF lệch {exif_dist}m so với vị trí báo cáo")

        raw_cap = exif_meta.get("captured_at")
        if isinstance(raw_cap, str) and raw_cap:
            exif_captured_at = raw_cap

        raw_age = exif_meta.get("image_age_hours")
        if isinstance(raw_age, (int, float)) and raw_age > 168:
            score -= 15
            days = int(round(raw_age / 24.0))
            flags.append(f"Ảnh chụp cách đây khoảng {days} ngày (quá 7 ngày)")

    # 5. AI visual authenticity check
    if is_authentic_scene is False:
        score -= 30
        detail = f": {authenticity_note}" if authenticity_note else ""
        flags.append(f"AI nghi ngờ ảnh không phải chụp hiện trường trực tiếp{detail}")
    elif is_authentic_scene is True:
        score += 5
        positives.append("AI xác nhận ảnh chụp hiện trường tự nhiên")

    final_score = max(0, min(100, int(round(score))))
    if final_score >= 75:
        level: Literal["HIGH", "MEDIUM", "LOW"] = "HIGH"
    elif final_score >= 45:
        level = "MEDIUM"
    else:
        level = "LOW"

    return {
        "trust_score": final_score,
        "trust_level": level,
        "reporter_total_reports": reporter_total_reports,
        "reporter_verified_reports": reporter_verified_reports,
        "reporter_rejected_reports": reporter_rejected_reports,
        "duplicate_image_ticket": duplicate_image_ticket,
        "exif_has_gps": exif_has_gps,
        "exif_gps_distance_m": exif_dist,
        "exif_captured_at": exif_captured_at,
        "is_authentic_scene": is_authentic_scene,
        "flags": flags,
        "positives": positives,
    }
