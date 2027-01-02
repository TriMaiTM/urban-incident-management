"""Unit tests for Anti-Cheat Citizen Rewards, Honor Leaderboard & Admin Verification."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
from httpx import ASGITransport

from app.api.deps import get_current_user, get_current_user_optional, get_db
from app.main import app
from app.models.reward import CitizenRewardTier, RewardCatalogItem, RewardRedemption
from app.models.user import User
from app.services.rewards import (
    MAX_REWARDED_REPORTS_PER_DAY,
    aggregate_citizen_points,
    evaluate_incident_points,
    resolve_citizen_tier,
)


def _fake_incident(
    *,
    status: str = "TRIAGED",
    priority: str = "NORMAL",
    duplicate_count: int = 0,
    is_duplicate_of_id=None,
    ai_raw: dict | None = None,
    history: list | None = None,
    created_at: datetime | None = None,
    citizen_id=None,
    district: str = "Hải Châu",
    ticket_code: str = "DN-202612-0001",
):
    return SimpleNamespace(
        id=uuid4(),
        ticket_code=ticket_code,
        title="Sự cố thử nghiệm",
        status=status,
        priority=priority,
        duplicate_count=duplicate_count,
        is_duplicate_of_id=is_duplicate_of_id,
        ai_classification_raw=ai_raw or {},
        history=history or [],
        created_at=created_at or datetime.now(timezone.utc),
        citizen_id=citizen_id,
        district=district,
    )


def _fake_tier_rows() -> list[CitizenRewardTier]:
    return [
        CitizenRewardTier(id=uuid4(), code="ACTIVE_CITIZEN", name="Công dân Tích cực", min_points=0, badge_color="#64748b", perks="Tích điểm", sort_order=1),
        CitizenRewardTier(id=uuid4(), code="STREET_GUARDIAN", name="Người gác phố", min_points=50, badge_color="#16a34a", perks="Voucher", sort_order=2),
        CitizenRewardTier(id=uuid4(), code="URBAN_AMBASSADOR", name="Đại sứ Đô thị", min_points=150, badge_color="#f97316", perks="Quà", sort_order=3),
        CitizenRewardTier(id=uuid4(), code="DIGITAL_CITIZEN", name="Công dân Số Tiêu biểu", min_points=300, badge_color="#e5251b", perks="Chứng nhận", sort_order=4),
    ]


def test_evaluate_incident_points_anti_cheat_rules():
    pts, _, kind = evaluate_incident_points(_fake_incident(status="SUBMITTED"))
    assert pts == 0 and kind == "pending"

    pts, _, kind = evaluate_incident_points(
        _fake_incident(
            status="CLOSED",
            priority="EMERGENCY",
            duplicate_count=3,
            ai_raw={"exif_meta": {"exif_gps_distance_m": 40}},
        )
    )
    assert pts == 36 and kind == "verified"

    pts, _, kind = evaluate_incident_points(
        _fake_incident(status="TRIAGED", ai_raw={"duplicate_image_ticket": "DN-202611-0001"})
    )
    assert pts == 0 and kind == "suspicious"

    pts, _, kind = evaluate_incident_points(
        _fake_incident(status="TRIAGED", ai_raw={"is_authentic_scene": False})
    )
    assert pts == 0 and kind == "suspicious"

    pts, _, kind = evaluate_incident_points(_fake_incident(status="REJECTED"))
    assert pts == -15 and kind == "rejected_spam"

    self_cancel_hist = [SimpleNamespace(to_status="REJECTED", note="Công dân tự hủy phản ánh")]
    pts, _, kind = evaluate_incident_points(_fake_incident(status="REJECTED", history=self_cancel_hist))
    assert pts == 0 and kind == "self_cancelled"


def test_aggregate_points_daily_cap_and_custom_tiers():
    now = datetime.now(timezone.utc)
    incs = [
        _fake_incident(status="TRIAGED", priority="NORMAL", created_at=now + timedelta(minutes=i))
        for i in range(MAX_REWARDED_REPORTS_PER_DAY + 2)
    ]
    summary = aggregate_citizen_points(incs, total_redeemed_points=30)
    assert summary["verified_reports"] == MAX_REWARDED_REPORTS_PER_DAY + 2
    assert summary["lifetime_points"] == 50
    assert summary["available_points"] == 20
    assert summary["tier"]["code"] == "STREET_GUARDIAN"
    assert resolve_citizen_tier(320)["code"] == "DIGITAL_CITIZEN"

    custom_tiers = [
        {"code": "NEWBIE", "name": "Khởi đầu", "min_points": 0, "badge_color": "#000000", "perks": None},
        {"code": "HERO", "name": "Hiệp sĩ phố", "min_points": 40, "badge_color": "#ff0000", "perks": "Quà VIP"},
    ]
    resolved = resolve_citizen_tier(50, tiers=custom_tiers)
    assert resolved["code"] == "HERO"
    assert resolved["name"] == "Hiệp sĩ phố"
    assert resolved["next_tier_name"] is None


@pytest.mark.asyncio
async def test_leaderboard_masks_names_for_guest_and_ranks_correctly():
    u1 = User(id=uuid4(), email="a@danang.gov.vn", role="CITIZEN", full_name="Nguyễn Văn An", auth_provider="LOCAL", is_locked=False)
    u2 = User(id=uuid4(), email="b@danang.gov.vn", role="CITIZEN", full_name="Trần Thị Bình", auth_provider="LOCAL", is_locked=False)

    incs = [
        _fake_incident(status="CLOSED", priority="EMERGENCY", citizen_id=u2.id, ticket_code="DN-1"),
        _fake_incident(status="TRIAGED", priority="NORMAL", citizen_id=u1.id, ticket_code="DN-2"),
    ]

    mock_db = MagicMock()
    mock_db.execute = AsyncMock(
        side_effect=[
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: _fake_tier_rows())),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: incs)),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [u1, u2])),
        ]
    )
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_user_optional] = lambda: None

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/rewards/leaderboard")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_contributors"] == 2
        assert body["items"][0]["rank"] == 1
        assert body["items"][0]["lifetime_points"] == 25
        assert body["items"][0]["display_name"] != "Trần Thị Bình"
        assert "Trần" in body["items"][0]["display_name"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_redeem_reward_checks_balance_stock_and_creates_voucher():
    citizen = User(id=uuid4(), email="c@danang.gov.vn", role="CITIZEN", full_name="Lê Minh Châu", auth_provider="LOCAL", is_locked=False)
    now = datetime.now(timezone.utc)
    incs = [
        _fake_incident(status="CLOSED", priority="EMERGENCY", citizen_id=citizen.id, created_at=now - timedelta(days=i))
        for i in range(3)
    ]

    bus_item = RewardCatalogItem(
        id=uuid4(),
        code="VOUCHER_BUS_10",
        name="Thẻ 10 lượt xe buýt",
        description="Mô tả",
        partner_name="DATRAMAC",
        points_cost=50,
        category="VOUCHER",
        image_url=None,
        usage_instructions="Xuất trình mã",
        stock_quantity=2,
        valid_days=60,
        is_printable_certificate=False,
        is_active=True,
        sort_order=1,
    )
    sold_out_item = RewardCatalogItem(
        id=uuid4(),
        code="GIFT_SOLD_OUT",
        name="Quà hết hàng",
        description="",
        partner_name="IOC",
        points_cost=10,
        category="GIFT",
        stock_quantity=0,
        valid_days=30,
        is_printable_certificate=False,
        is_active=True,
        sort_order=2,
    )

    mock_db = MagicMock()

    def _fake_refresh(obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid4()
        if getattr(obj, "created_at", None) is None:
            obj.created_at = now

    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock(side_effect=_fake_refresh)
    mock_db.execute = AsyncMock(
        side_effect=[
            # Call 1: redeem bus voucher (ok, decrements stock 2 -> 1)
            SimpleNamespace(),
            SimpleNamespace(scalar_one_or_none=lambda: bus_item),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: incs)),
            SimpleNamespace(scalar=lambda: 0),
            # Call 2: redeem sold out gift (400)
            SimpleNamespace(),
            SimpleNamespace(scalar_one_or_none=lambda: sold_out_item),
            # Call 3: redeem expensive gift (insufficient points 25 < 150)
            SimpleNamespace(),
            SimpleNamespace(scalar_one_or_none=lambda: None),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: incs)),
            SimpleNamespace(scalar=lambda: 50),
        ]
    )

    app.dependency_overrides[get_current_user] = lambda: citizen
    app.dependency_overrides[get_db] = lambda: mock_db

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r_ok = await client.post("/api/v1/rewards/redeem", json={"reward_code": "VOUCHER_BUS_10"})
            assert r_ok.status_code == 201
            data = r_ok.json()
            assert data["voucher_code"].startswith("DN-RWD-")
            assert data["partner_name"] == "DATRAMAC"
            assert data["expires_at"] is not None
            assert bus_item.stock_quantity == 1

            r_sold_out = await client.post("/api/v1/rewards/redeem", json={"reward_code": "GIFT_SOLD_OUT"})
            assert r_sold_out.status_code == 400

            r_fail = await client.post("/api/v1/rewards/redeem", json={"reward_code": "GIFT_HELMET_DN"})
            assert r_fail.status_code == 400
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_citizen_use_voucher_and_reject_double_use():
    citizen = User(id=uuid4(), email="u@danang.gov.vn", role="CITIZEN", full_name="Phạm Hùng", auth_provider="LOCAL", is_locked=False)
    now = datetime.now(timezone.utc)
    redemption = RewardRedemption(
        id=uuid4(),
        user_id=citizen.id,
        reward_code="VOUCHER_BUS_10",
        reward_name="Thẻ xe buýt",
        points_cost=50,
        voucher_code="DN-RWD-ABC123",
        status="ISSUED",
        expires_at=now + timedelta(days=30),
        created_at=now,
    )

    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock()
    mock_db.execute = AsyncMock(
        side_effect=[
            SimpleNamespace(scalar_one_or_none=lambda: redemption),
            SimpleNamespace(scalar_one_or_none=lambda: redemption),
        ]
    )

    app.dependency_overrides[get_current_user] = lambda: citizen
    app.dependency_overrides[get_db] = lambda: mock_db

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.post(f"/api/v1/rewards/redemptions/{redemption.id}/use", json={"note": "Dùng tuyến R16"})
            assert r1.status_code == 200
            assert r1.json()["status"] == "USED"
            assert r1.json()["used_at"] is not None

            r2 = await client.post(f"/api/v1/rewards/redemptions/{redemption.id}/use")
            assert r2.status_code == 400
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_verify_use_and_update_tiers_and_create_catalog():
    admin = User(id=uuid4(), email="admin@danang.gov.vn", role="ADMIN", full_name="Quản trị viên", auth_provider="LOCAL", is_locked=False)
    citizen = User(id=uuid4(), email="cit@danang.gov.vn", role="CITIZEN", full_name="Trần Nam", auth_provider="LOCAL", is_locked=False)
    now = datetime.now(timezone.utc)
    redemption = RewardRedemption(
        id=uuid4(),
        user_id=citizen.id,
        reward_code="GIFT_HELMET_DN",
        reward_name="Nón bảo hiểm",
        points_cost=150,
        voucher_code="DN-RWD-XYZ789",
        status="ISSUED",
        expires_at=now + timedelta(days=30),
        created_at=now,
    )

    def _fake_refresh(obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid4()

    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock(side_effect=_fake_refresh)
    mock_db.execute = AsyncMock(
        side_effect=[
            # verify-use
            SimpleNamespace(scalar_one_or_none=lambda: redemption),
            SimpleNamespace(scalar_one_or_none=lambda: citizen),
            # create catalog (check duplicate)
            SimpleNamespace(scalar_one_or_none=lambda: None),
            # update tiers (existing rows, delete, reload)
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: _fake_tier_rows())),
        ]
    )

    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[get_db] = lambda: mock_db

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            rv = await client.post(f"/api/v1/rewards/admin/redemptions/{redemption.id}/verify-use", json={"note": "Đã trao tại quầy"})
            assert rv.status_code == 200
            assert rv.json()["status"] == "USED"
            assert rv.json()["citizen_name"] == "Trần Nam"

            rc = await client.post(
                "/api/v1/rewards/admin/catalog",
                json={
                    "code": "VOUCHER_PARK",
                    "name": "Vé công viên",
                    "points_cost": 40,
                    "category": "VOUCHER",
                    "valid_days": 30,
                },
            )
            assert rc.status_code == 201
            assert rc.json()["code"] == "VOUCHER_PARK"

            rt_bad = await client.put(
                "/api/v1/rewards/admin/tiers",
                json={"tiers": [{"code": "ONLY", "name": "Bắt đầu cao", "min_points": 20}]},
            )
            assert rt_bad.status_code == 400

            rt_ok = await client.put(
                "/api/v1/rewards/admin/tiers",
                json={
                    "tiers": [
                        {"code": "ACTIVE_CITIZEN", "name": "Công dân Mới", "min_points": 0, "badge_color": "#64748b"},
                        {"code": "PRO", "name": "Công dân Xuất sắc", "min_points": 100, "badge_color": "#e5251b"},
                    ]
                },
            )
            assert rt_ok.status_code == 200
            assert len(rt_ok.json()) >= 1
    finally:
        app.dependency_overrides.clear()
