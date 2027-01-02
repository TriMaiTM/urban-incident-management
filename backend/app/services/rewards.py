"""Anti-cheat Citizen Rewards & Honor Leaderboard calculation service."""

from __future__ import annotations

import secrets
import string
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import TypedDict

try:
    from zoneinfo import ZoneInfo

    _VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
except Exception:
    _VN_TZ = timezone(timedelta(hours=7))

VERIFIED_STATUSES: set[str] = {
    "TRIAGED",
    "ASSIGNED",
    "IN_PROGRESS",
    "RESOLVED",
    "CONFIRMED",
    "CLOSED",
}

MAX_REWARDED_REPORTS_PER_DAY = 5


class RewardCatalogItemData(TypedDict):
    code: str
    name: str
    description: str
    partner_name: str
    points_cost: int
    category: str
    image_url: str | None
    usage_instructions: str
    stock_quantity: int | None
    valid_days: int
    is_printable_certificate: bool
    is_active: bool
    sort_order: int


class CitizenTierData(TypedDict):
    code: str
    name: str
    min_points: int
    badge_color: str
    perks: str
    sort_order: int


class CitizenTier(TypedDict):
    code: str
    name: str
    min_points: int
    badge_color: str
    perks: str | None
    next_tier_name: str | None
    next_tier_points: int | None


REWARD_CATALOG: list[RewardCatalogItemData] = [
    {
        "code": "VOUCHER_BUS_10",
        "name": "Thẻ 10 lượt xe buýt trợ giá Đà Nẵng",
        "description": "Áp dụng trên toàn bộ tuyến xe buýt trợ giá nội thành Đà Nẵng trong 60 ngày.",
        "partner_name": "Trung tâm Điều hành Đèn tín hiệu & Vận tải công cộng (DATRAMAC)",
        "points_cost": 50,
        "category": "VOUCHER",
        "image_url": None,
        "usage_instructions": "1. Mở Ví quà và chọn mã voucher này.\n2. Xuất trình mã QR hoặc đọc mã DN-RWD-XXXXXX cho nhân viên soát vé/điểm phát hành thẻ.\n3. Nhấn xác nhận đã sử dụng sau khi kích hoạt.",
        "stock_quantity": 200,
        "valid_days": 60,
        "is_printable_certificate": False,
        "is_active": True,
        "sort_order": 1,
    },
    {
        "code": "VOUCHER_GREEN_CAFE",
        "name": "Phiếu đồ uống đối tác Xanh Đà Nẵng (30.000đ)",
        "description": "Quy đổi tại các điểm cà phê không rác thải nhựa đồng hành cùng chương trình.",
        "partner_name": "Mạng lưới Quán Cà phê Xanh Đà Nẵng",
        "points_cost": 80,
        "category": "VOUCHER",
        "image_url": None,
        "usage_instructions": "1. Xuất trình mã QR trên màn hình tại quầy thu ngân đối tác.\n2. Nhân viên đối chiếu mã DN-RWD-XXXXXX và giảm trực tiếp 30.000đ.\n3. Không quy đổi thành tiền mặt, áp dụng 1 lần duy nhất.",
        "stock_quantity": 150,
        "valid_days": 45,
        "is_printable_certificate": False,
        "is_active": True,
        "sort_order": 2,
    },
    {
        "code": "GIFT_HELMET_DN",
        "name": "Nón bảo hiểm Đô thị Thông minh Đà Nẵng",
        "description": "Nón bảo hiểm đạt chuẩn QCVN, nhận trực tiếp tại Bộ phận Một cửa UBND Quận hoặc IOC.",
        "partner_name": "Trung tâm Giám sát Điều hành Thông minh (IOC Đà Nẵng)",
        "points_cost": 150,
        "category": "GIFT",
        "image_url": None,
        "usage_instructions": "1. Mang CCCD và mở mã QR trong Ví quà khi đến Bộ phận Một cửa UBND Quận hoặc IOC (24 Trần Phú).\n2. Cán bộ quầy tra cứu mã DN-RWD-XXXXXX và trao quà.\n3. Thời gian nhận: 08:00–17:00 từ Thứ 2 đến Thứ 6.",
        "stock_quantity": 50,
        "valid_days": 90,
        "is_printable_certificate": False,
        "is_active": True,
        "sort_order": 3,
    },
    {
        "code": "GIFT_FIRST_AID",
        "name": "Bộ túi sơ cứu an toàn giao thông gia đình",
        "description": "Bộ dụng cụ y tế sơ cứu cơ bản kèm còi phản quang an toàn mùa mưa bão.",
        "partner_name": "Ban An toàn Giao thông TP. Đà Nẵng",
        "points_cost": 200,
        "category": "GIFT",
        "image_url": None,
        "usage_instructions": "1. Xuất trình mã DN-RWD-XXXXXX tại quầy tiếp nhận UBND Quận hoặc IOC Đà Nẵng.\n2. Cán bộ xác thực trạng thái mã trên hệ thống trước khi bàn giao.\n3. Kiểm tra đầy đủ dụng cụ trước khi ký nhận.",
        "stock_quantity": 40,
        "valid_days": 90,
        "is_printable_certificate": False,
        "is_active": True,
        "sort_order": 4,
    },
    {
        "code": "CERT_DIGITAL_CITIZEN",
        "name": 'Giấy chứng nhận "Công dân Số Tiêu biểu Đà Nẵng"',
        "description": "Chứng nhận điện tử có mã xác thực và bản in chuẩn A4 ghi nhận đóng góp hạ tầng đô thị.",
        "partner_name": "UBND Thành phố Đà Nẵng",
        "points_cost": 300,
        "category": "CERTIFICATE",
        "image_url": None,
        "usage_instructions": "1. Mở Ví quà và chọn Giấy chứng nhận của bạn.\n2. Nhấn 'In A4' để lưu PDF hoặc in bản cứng có mã xác thực DN-RWD-XXXXXX.\n3. Không hết hạn sử dụng.",
        "stock_quantity": None,
        "valid_days": 0,
        "is_printable_certificate": True,
        "is_active": True,
        "sort_order": 5,
    },
]

REWARD_CATALOG_BY_CODE: dict[str, RewardCatalogItemData] = {
    item["code"]: item for item in REWARD_CATALOG
}

DEFAULT_TIERS: list[CitizenTierData] = [
    {
        "code": "ACTIVE_CITIZEN",
        "name": "Công dân Tích cực",
        "min_points": 0,
        "badge_color": "#64748b",
        "perks": "Tích điểm cho mọi phản ánh hợp lệ",
        "sort_order": 1,
    },
    {
        "code": "STREET_GUARDIAN",
        "name": "Người gác phố",
        "min_points": 50,
        "badge_color": "#16a34a",
        "perks": "Mở khóa voucher xe buýt & đối tác xanh",
        "sort_order": 2,
    },
    {
        "code": "URBAN_AMBASSADOR",
        "name": "Đại sứ Đô thị",
        "min_points": 150,
        "badge_color": "#f97316",
        "perks": "Đổi quà hiện vật tại Một cửa / IOC",
        "sort_order": 3,
    },
    {
        "code": "DIGITAL_CITIZEN",
        "name": "Công dân Số Tiêu biểu",
        "min_points": 300,
        "badge_color": "#e5251b",
        "perks": "Đủ điều kiện cấp Giấy chứng nhận Công dân Số",
        "sort_order": 4,
    },
]


def _normalize_tier_rows(tiers: list[dict[str, object]] | None) -> list[dict[str, object]]:
    source = tiers if tiers else [dict(t) for t in DEFAULT_TIERS]
    ordered = sorted(source, key=lambda t: int(t.get("min_points", 0) or 0))
    return ordered


def resolve_citizen_tier(
    lifetime_points: int,
    tiers: list[dict[str, object]] | None = None,
) -> CitizenTier:
    """Resolve current honor tier and progress target to next tier."""
    ordered = _normalize_tier_rows(tiers)
    pts = max(0, int(lifetime_points))
    current_idx = 0
    for idx, tier in enumerate(ordered):
        if pts >= int(tier.get("min_points", 0) or 0):
            current_idx = idx
    cur = ordered[current_idx]
    next_name: str | None = None
    next_pts: int | None = None
    if current_idx + 1 < len(ordered):
        nxt = ordered[current_idx + 1]
        next_name = str(nxt.get("name", ""))
        next_pts = int(nxt.get("min_points", 0) or 0)
    perks_val = cur.get("perks")
    return {
        "code": str(cur.get("code", "ACTIVE_CITIZEN")),
        "name": str(cur.get("name", "Công dân Tích cực")),
        "min_points": int(cur.get("min_points", 0) or 0),
        "badge_color": str(cur.get("badge_color") or "#111111"),
        "perks": str(perks_val) if perks_val else None,
        "next_tier_name": next_name,
        "next_tier_points": next_pts,
    }


def generate_voucher_code() -> str:
    """Generate a unique human-readable GovTech reward voucher code (DN-RWD-XXXXXX)."""
    alphabet = string.ascii_uppercase + string.digits
    suffix = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"DN-RWD-{suffix}"


def _is_self_cancelled(incident: object) -> bool:
    citizen_id = getattr(incident, "citizen_id", None)
    history = getattr(incident, "history", None) or []
    for h in history:
        if getattr(h, "to_status", None) == "REJECTED":
            actor_id = getattr(h, "actor_id", None)
            if citizen_id is not None and actor_id is not None and actor_id == citizen_id:
                return True
            if actor_id is None:
                note = str(getattr(h, "note", "") or "").strip().lower()
                if note == "công dân tự hủy phản ánh":
                    return True
    return False


def evaluate_incident_points(incident: object) -> tuple[int, list[str], str]:
    """Compute anti-cheat points for a single incident.

    Returns (delta_points, breakdown_reasons, outcome_kind) where outcome_kind is one of:
    'verified', 'rejected_spam', 'self_cancelled', 'suspicious', 'pending', 'duplicate_merged'.
    """
    status = str(getattr(incident, "status", "SUBMITTED") or "SUBMITTED").upper()
    if getattr(incident, "is_duplicate_of_id", None) is not None:
        return 0, ["Phiếu đã được gộp vào phiếu chính"], "duplicate_merged"

    if status == "SUBMITTED":
        return 0, ["Chờ IOC xác thực để cộng điểm"], "pending"

    if status == "REJECTED":
        if _is_self_cancelled(incident):
            return 0, ["Công dân tự hủy phản ánh (không trừ điểm)"], "self_cancelled"
        return -15, ["Phản ánh bị IOC từ chối (-15 điểm)"], "rejected_spam"

    if status not in VERIFIED_STATUSES:
        return 0, [], "pending"

    raw_ai = getattr(incident, "ai_classification_raw", None)
    ai_dict = raw_ai if isinstance(raw_ai, dict) else {}

    # Anti-cheat: disqualify duplicated image reuse or AI-flagged non-authentic scenes
    if ai_dict.get("duplicate_image_ticket"):
        return 0, ["Ảnh trùng lặp với phiếu trước đó (không cộng điểm)"], "suspicious"
    if ai_dict.get("is_authentic_scene") is False:
        return 0, ["Ảnh không đạt xác thực hiện trường (không cộng điểm)"], "suspicious"

    points = 10
    reasons = ["Phản ánh được IOC xác thực (+10)"]

    priority = str(getattr(incident, "priority", "NORMAL") or "NORMAL").upper()
    if priority == "EMERGENCY":
        points += 10
        reasons.append("Phát hiện sự cố Khẩn cấp (+10)")
    elif priority == "HIGH":
        points += 5
        reasons.append("Phát hiện sự cố mức Cao (+5)")

    if status == "CLOSED":
        points += 5
        reasons.append("Hoàn tất & nghiệm thu đóng phiếu (+5)")

    exif_meta = ai_dict.get("exif_meta")
    if isinstance(exif_meta, dict):
        exif_dist = exif_meta.get("exif_gps_distance_m")
        if isinstance(exif_dist, (int, float)) and exif_dist <= 150:
            points += 5
            reasons.append("Ảnh chụp khớp GPS hiện trường (+5)")

    dup_count = int(getattr(incident, "duplicate_count", 0) or 0)
    if dup_count > 0:
        crowd_bonus = min(10, dup_count * 2)
        points += crowd_bonus
        reasons.append(f"Cộng đồng xác nhận +{dup_count} (+{crowd_bonus})")

    return points, reasons, "verified"


class CitizenPointSummary(TypedDict):
    lifetime_points: int
    available_points: int
    total_redeemed_points: int
    verified_reports: int
    rejected_reports: int
    total_evaluated_reports: int
    accuracy_rate: float
    tier: CitizenTier
    ledger: list[dict[str, object]]


def aggregate_citizen_points(
    incidents: list[object],
    total_redeemed_points: int = 0,
    tiers: list[dict[str, object]] | None = None,
) -> CitizenPointSummary:
    """Aggregate lifetime points, available points, accuracy rate, and per-incident ledger with daily cap."""
    ordered = sorted(
        incidents,
        key=lambda inc: getattr(inc, "created_at", None) or datetime.min.replace(tzinfo=timezone.utc),
    )

    daily_rewarded: dict[str, int] = defaultdict(int)
    raw_points = 0
    verified_count = 0
    rejected_count = 0
    ledger: list[dict[str, object]] = []

    for inc in ordered:
        pts, reasons, kind = evaluate_incident_points(inc)
        created_at = getattr(inc, "created_at", None)
        if isinstance(created_at, datetime):
            if created_at.tzinfo is None:
                local_dt = created_at.replace(tzinfo=timezone.utc).astimezone(_VN_TZ)
            else:
                local_dt = created_at.astimezone(_VN_TZ)
            day_key = local_dt.strftime("%Y-%m-%d")
        else:
            day_key = "unknown"

        if kind == "verified":
            verified_count += 1
            if daily_rewarded[day_key] >= MAX_REWARDED_REPORTS_PER_DAY:
                pts = 0
                reasons = [f"Đạt giới hạn {MAX_REWARDED_REPORTS_PER_DAY} phiếu có điểm/ngày"]
            else:
                daily_rewarded[day_key] += 1
        elif kind == "rejected_spam":
            rejected_count += 1

        raw_points += pts
        ledger.append(
            {
                "ticket_code": str(getattr(inc, "ticket_code", "")),
                "title": str(getattr(inc, "title", "")),
                "status": str(getattr(inc, "status", "")),
                "points": pts,
                "reasons": reasons,
                "created_at": created_at.isoformat() if isinstance(created_at, datetime) else None,
            }
        )

    lifetime_points = max(0, raw_points)
    available_points = max(0, lifetime_points - max(0, int(total_redeemed_points)))
    total_evaluated = verified_count + rejected_count
    accuracy_rate = round((verified_count / total_evaluated) * 100.0, 1) if total_evaluated > 0 else 100.0

    ledger.reverse()

    return {
        "lifetime_points": lifetime_points,
        "available_points": available_points,
        "total_redeemed_points": max(0, int(total_redeemed_points)),
        "verified_reports": verified_count,
        "rejected_reports": rejected_count,
        "total_evaluated_reports": total_evaluated,
        "accuracy_rate": accuracy_rate,
        "tier": resolve_citizen_tier(lifetime_points, tiers=tiers),
        "ledger": ledger,
    }
