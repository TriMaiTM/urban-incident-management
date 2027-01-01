"""Unit tests for Anti-Cheat Citizen Rewards & Honor Leaderboard."""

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
from app.models.incident import IncidentHistory
from app.models.reward import RewardRedemption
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


def test_evaluate_incident_points_anti_cheat_rules():
    # 1. Pending SUBMITTED yields 0
    pts, _, kind = evaluate_incident_points(_fake_incident(status="SUBMITTED"))
    assert pts == 0 and kind == "pending"

    # 2. Verified EMERGENCY + CLOSED + EXIF <= 150m + 3 crowd confirmations
    #    10 + 10 (EMERGENCY) + 5 (CLOSED) + 5 (EXIF) + 6 (3*2 crowd) = 36
    pts, _, kind = evaluate_incident_points(
        _fake_incident(
            status="CLOSED",
            priority="EMERGENCY",
            duplicate_count=3,
            ai_raw={"exif_meta": {"exif_gps_distance_m": 40}},
        )
    )
    assert pts == 36 and kind == "verified"

    # 3. Duplicate image reuse -> 0 points
    pts, _, kind = evaluate_incident_points(
        _fake_incident(status="TRIAGED", ai_raw={"duplicate_image_ticket": "DN-202611-0001"})
    )
    assert pts == 0 and kind == "suspicious"

    # 4. AI non-authentic scene -> 0 points
    pts, _, kind = evaluate_incident_points(
        _fake_incident(status="TRIAGED", ai_raw={"is_authentic_scene": False})
    )
    assert pts == 0 and kind == "suspicious"

    # 5. Rejected spam -> -15 points
    pts, _, kind = evaluate_incident_points(_fake_incident(status="REJECTED"))
    assert pts == -15 and kind == "rejected_spam"

    # 6. Citizen self-cancelled -> 0 penalty
    self_cancel_hist = [SimpleNamespace(to_status="REJECTED", note="Công dân tự hủy phản ánh")]
    pts, _, kind = evaluate_incident_points(_fake_incident(status="REJECTED", history=self_cancel_hist))
    assert pts == 0 and kind == "self_cancelled"


def test_aggregate_points_daily_cap_and_lifetime_vs_available():
    now = datetime.now(timezone.utc)
    # 7 verified NORMAL reports on the same day -> only 5 should be rewarded (5 * 10 = 50)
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


@pytest.mark.asyncio
async def test_leaderboard_masks_names_for_guest_and_ranks_correctly():
    u1 = User(id=uuid4(), email="a@danang.gov.vn", role="CITIZEN", full_name="Nguyễn Văn An", auth_provider="LOCAL", is_locked=False)
    u2 = User(id=uuid4(), email="b@danang.gov.vn", role="CITIZEN", full_name="Trần Thị Bình", auth_provider="LOCAL", is_locked=False)

    incs = [
        _fake_incident(status="CLOSED", priority="EMERGENCY", citizen_id=u2.id, ticket_code="DN-1"),  # 25 pts
        _fake_incident(status="TRIAGED", priority="NORMAL", citizen_id=u1.id, ticket_code="DN-2"),   # 10 pts
    ]

    mock_db = MagicMock()
    mock_db.execute = AsyncMock(
        side_effect=[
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
        # Guest view must abbreviate name per Decree 13
        assert body["items"][0]["display_name"] != "Trần Thị Bình"
        assert "Trần" in body["items"][0]["display_name"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_redeem_reward_checks_balance_and_creates_voucher():
    citizen = User(id=uuid4(), email="c@danang.gov.vn", role="CITIZEN", full_name="Lê Minh Châu", auth_provider="LOCAL", is_locked=False)
    # 3 verified EMERGENCY+CLOSED reports = 75 points
    now = datetime.now(timezone.utc)
    incs = [
        _fake_incident(status="CLOSED", priority="EMERGENCY", citizen_id=citizen.id, created_at=now - timedelta(days=i))
        for i in range(3)
    ]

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
            # Call 1: lock user row + redeem 50-pt voucher (enough: 75 available)
            SimpleNamespace(),
            SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: incs)),
            SimpleNamespace(scalar=lambda: 0),
            # Call 2: lock user row + redeem 150-pt helmet (insufficient: 25 available after 50 redeemed)
            SimpleNamespace(),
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
            assert r_ok.json()["voucher_code"].startswith("DN-RWD-")

            r_fail = await client.post("/api/v1/rewards/redeem", json={"reward_code": "GIFT_HELMET_DN"})
            assert r_fail.status_code == 400
    finally:
        app.dependency_overrides.clear()
