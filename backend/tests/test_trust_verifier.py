"""Unit tests for multi-layer Reporter Trust Score & Evidence Authenticity Verification."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from geoalchemy2.shape import from_shape
from httpx import ASGITransport
from shapely.geometry import Point

from app.api.deps import get_current_user, get_db
from app.main import app
from app.models.incident import Incident
from app.models.user import User
from app.services.trust_verifier import (
    compute_image_sha256,
    evaluate_incident_trust,
    extract_exif_metadata,
)


def test_trust_score_high_for_verified_reporter_with_crowd_and_exif():
    res = evaluate_incident_trust(
        reporter_total_reports=4,
        reporter_verified_reports=4,
        reporter_rejected_reports=0,
        duplicate_count=2,
        exif_meta={"exif_gps_distance_m": 25, "image_age_hours": 1.5, "captured_at": "2026-12-04T09:00:00+00:00"},
        duplicate_image_ticket=None,
        is_authentic_scene=True,
    )
    assert res["trust_level"] == "HIGH"
    assert res["trust_score"] == 100
    assert res["flags"] == []
    assert len(res["positives"]) >= 3


def test_trust_score_low_for_reused_image_and_rejected_history():
    res = evaluate_incident_trust(
        reporter_total_reports=3,
        reporter_verified_reports=0,
        reporter_rejected_reports=2,
        duplicate_count=0,
        exif_meta={"exif_gps_distance_m": 2400, "image_age_hours": 240.0},
        duplicate_image_ticket="DN-202611-0099",
        is_authentic_scene=False,
        authenticity_note="Ảnh chụp màn hình từ báo mạng",
    )
    assert res["trust_level"] == "LOW"
    assert res["trust_score"] < 45
    assert any("DN-202611-0099" in f for f in res["flags"])
    assert any("2400m" in f for f in res["flags"])
    assert any("màn hình" in f for f in res["flags"])


def test_compute_sha256_and_safe_exif_on_non_exif_bytes():
    h1 = compute_image_sha256(b"hello-world")
    h2 = compute_image_sha256(b"hello-world")
    assert h1 == h2 and len(h1) == 64

    meta = extract_exif_metadata(b"not-an-image")
    assert meta["has_exif"] is False
    assert meta["exif_gps_distance_m"] is None


@pytest.mark.asyncio
async def test_get_incident_trust_endpoint_dispatcher_only():
    dispatcher = User(
        id=uuid4(),
        email="dispatcher@danang.gov.vn",
        role="DISPATCHER",
        full_name="IOC Dispatcher",
        auth_provider="LOCAL",
    )
    citizen_id = uuid4()
    now = datetime.now(timezone.utc)
    incident = Incident(
        id=uuid4(),
        ticket_code="DN-202612-8888",
        title="Ngập đường Bạch Đằng",
        description="Ngập sâu 25cm",
        status="SUBMITTED",
        priority="HIGH",
        channel="WEB",
        citizen_id=citizen_id,
        citizen_contact="0905000004",
        location=from_shape(Point(108.225, 16.068), srid=4326),
        address_text="36 Bạch Đằng, Hải Châu",
        district="Hải Châu",
        duplicate_count=1,
        ai_classification_raw={
            "duplicate_image_ticket": "DN-202611-0002",
            "is_authentic_scene": False,
            "authenticity_note": "Có logo trang tin tức",
            "exif_meta": {"exif_gps_distance_m": 1200},
        },
        created_at=now,
        updated_at=now,
    )

    mock_db = MagicMock()
    past_items = [
        SimpleNamespace(status="ASSIGNED", history=[]),
        SimpleNamespace(status="REJECTED", history=[]),
    ]
    mock_scalars = SimpleNamespace(all=lambda: past_items)
    mock_db.execute = AsyncMock(return_value=SimpleNamespace(scalars=lambda: mock_scalars))

    app.dependency_overrides[get_current_user] = lambda: dispatcher
    app.dependency_overrides[get_db] = lambda: mock_db

    try:
        with patch("app.api.v1.endpoints.incidents._resolve_incident", return_value=incident):
            async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                resp = await client.get(f"/api/v1/incidents/{incident.ticket_code}/trust")
        assert resp.status_code == 200
        body = resp.json()
        assert body["ticket_code"] == "DN-202612-8888"
        assert body["trust_level"] == "LOW"
        assert body["reporter_total_reports"] == 2
        assert body["reporter_verified_reports"] == 1
        assert body["reporter_rejected_reports"] == 1
        assert body["duplicate_image_ticket"] == "DN-202611-0002"
        assert len(body["flags"]) >= 3
    finally:
        app.dependency_overrides.clear()
