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


class RewardCatalogItem(TypedDict):
    code: str
    name: str
    description: str
    points_cost: int
    category: str
    is_printable_certificate: bool


class CitizenTier(TypedDict):
    code: str
    name: str
    min_points: int
    next_tier_name: str | None
    next_tier_points: int | None


REWARD_CATALOG: list[RewardCatalogItem] = [
    {
        "code": "VOUCHER_BUS_10",
        "name": "Thẻ 10 lượt xe buýt trợ giá Đà Nẵng",
        "description": "Áp dụng trên toàn bộ tuyến xe buýt trợ giá nội thành Đà Nẵng trong 60 ngày.",
        "points_cost": 50,
        "category": "VOUCHER",
        "is_printable_certificate": False,
    },
    {
        "code": "VOUCHER_GREEN_CAFE",
        "name": "Phiếu đồ uống đối tác Xanh Đà Nẵng (30.000đ)",
        "description": "Quy đổi tại các điểm cà phê không rác thải nhựa đồng hành cùng chương trình.",
        "points_cost": 80,
        "category": "VOUCHER",
        "is_printable_certificate": False,
    },
    {
        "code": "GIFT_HELMET_DN",
        "name": "Nón bảo hiểm Đô thị Thông minh Đà Nẵng",
        "description": "Nón bảo hiểm đạt chuẩn QCVN, nhận trực tiếp tại Bộ phận Một cửa UBND Quận hoặc IOC.",
        "points_cost": 150,
        "category": "GIFT",
        "is_printable_certificate": False,
    },
    {
        "code": "GIFT_FIRST_AID",
        "name": "Bộ túi sơ cứu an toàn giao thông gia đình",
        "description": "Bộ dụng cụ y tế sơ cứu cơ bản kèm còi phản quang an toàn mùa mưa bão.",
        "points_cost": 200,
        "category": "GIFT",
        "is_printable_certificate": False,
    },
    {
        "code": "CERT_DIGITAL_CITIZEN",
        "name": 'Giấy chứng nhận "Công dân Số Tiêu biểu Đà Nẵng"',
        "description": "Chứng nhận điện tử có mã xác thực và bản in chuẩn A4 ghi nhận đóng góp hạ tầng đô thị.",
        "points_cost": 300,
        "category": "CERTIFICATE",
        "is_printable_certificate": True,
    },
]

REWARD_CATALOG_BY_CODE: dict[str, RewardCatalogItem] = {item["code"]: item for item in REWARD_CATALOG}

_TIERS: list[tuple[str, str, int]] = [
    ("ACTIVE_CITIZEN", "Công dân Tích cực", 0),
    ("STREET_GUARDIAN", "Người gác phố", 50),
    ("URBAN_AMBASSADOR", "Đại sứ Đô thị", 150),
    ("DIGITAL_CITIZEN", "Công dân Số Tiêu biểu", 300),
]


def resolve_citizen_tier(lifetime_points: int) -> CitizenTier:
    """Resolve current honor tier and progress target to next tier."""
    pts = max(0, int(lifetime_points))
    current_idx = 0
    for idx, (_, _, threshold) in enumerate(_TIERS):
        if pts >= threshold:
            current_idx = idx
    code, name, min_pts = _TIERS[current_idx]
    next_name: str | None = None
    next_pts: int | None = None
    if current_idx + 1 < len(_TIERS):
        _, next_name, next_pts = _TIERS[current_idx + 1]
    return {
        "code": code,
        "name": name,
        "min_points": min_pts,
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
) -> CitizenPointSummary:
    """Aggregate lifetime points, available points, accuracy rate, and per-incident ledger with daily cap."""
    # Sort chronologically so the daily 5-report cap applies predictably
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

    # Newest first for UI display
    ledger.reverse()

    return {
        "lifetime_points": lifetime_points,
        "available_points": available_points,
        "total_redeemed_points": max(0, int(total_redeemed_points)),
        "verified_reports": verified_count,
        "rejected_reports": rejected_count,
        "total_evaluated_reports": total_evaluated,
        "accuracy_rate": accuracy_rate,
        "tier": resolve_citizen_tier(lifetime_points),
        "ledger": ledger,
    }
