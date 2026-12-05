"""Unit tests for Gemini Vision router, NĐ13 privacy box blur, citizen notes, and self-cancel."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import cv2
import httpx
import numpy as np
import pytest
from geoalchemy2.shape import from_shape
from httpx import ASGITransport
from shapely.geometry import Point

from app.api.deps import get_current_user, get_db
from app.core.config import settings
from app.main import app
from app.models.incident import Incident, IncidentHistory
from app.models.user import User
from app.services import ai_classifier
from app.services.anonymizer import blur_normalized_boxes


def _synthetic_jpeg_bytes() -> bytes:
    img = np.full((100, 100, 3), 200, dtype=np.uint8)
    cv2.rectangle(img, (20, 20), (80, 80), (0, 0, 255), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def _make_user(role: str = "CITIZEN", user_id=None) -> User:
    return User(
        id=user_id or uuid4(),
        email=f"{role.lower()}@danang.gov.vn",
        role=role,
        full_name="Nguyễn Văn Công Dân",
        auth_provider="LOCAL",
    )


def _make_incident(citizen_id, status: str = "SUBMITTED") -> Incident:
    now = datetime.now(timezone.utc)
    inc = Incident(
        id=uuid4(),
        ticket_code="DN-202612-0001",
        title="Ngập úng đường Lê Duẩn",
        description="Nước ngập sâu 30cm",
        status=status,
        priority="HIGH",
        channel="WEB",
        citizen_id=citizen_id,
        citizen_contact="0905123456",
        location=from_shape(Point(108.2208, 16.0611), srid=4326),
        address_text="124 Lê Duẩn, Hải Châu",
        district="Hải Châu",
        ward="Thạch Thang",
        duplicate_count=0,
        created_at=now,
        updated_at=now,
    )
    inc.category = None
    inc.assigned_department = None
    inc.assigned_technician = None
    inc.media = []
    inc.history = []
    inc.feedback = None
    return inc


@pytest.mark.asyncio
async def test_ai_classifier_routes_to_gemini_when_configured(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    mock_res = {
        "category_code": "STREETLIGHT",
        "priority": "HIGH",
        "suggested_department_code": "CCS_DN",
        "summary_vi": "Đèn đường bị vỡ chao đèn.",
        "hazard_warning": None,
        "confidence": 0.96,
        "repair_steps": ["Ngắt điện", "Thay đèn LED"],
        "repair_materials": ["Bóng LED 1 bộ"],
    }
    gemini_mock = AsyncMock(return_value=mock_res)
    ds_mock = AsyncMock()

    with (
        patch("app.services.ai_classifier.gemini_vision.classify_incident_image_gemini", gemini_mock),
        patch("app.services.ai_classifier.deepseek_vision.classify_incident_image", ds_mock),
    ):
        res = await ai_classifier.classify_incident_image("dummy.jpg", "")

    assert res["category_code"] == "STREETLIGHT"
    gemini_mock.assert_awaited_once()
    ds_mock.assert_not_awaited()


def test_blur_normalized_boxes_modifies_plate_and_face_regions(tmp_path: Path):
    img_path = tmp_path / "sample.jpg"
    img_path.write_bytes(_synthetic_jpeg_bytes())

    faces, plates = blur_normalized_boxes(
        img_path,
        img_path,
        [
            {"label": "face", "box_2d": [100, 100, 300, 300]},
            {"label": "plate", "box_2d": [650, 380, 820, 620]},
            # Oversized box (e.g. whole vehicle) must be ignored
            {"label": "plate", "box_2d": [100, 100, 900, 900]},
            # Unrelated label must be ignored
            {"label": "sign", "box_2d": [200, 400, 300, 500]},
        ],
    )
    assert faces == 1
    assert plates == 1


@pytest.mark.asyncio
async def test_analyze_image_applies_privacy_boxes_and_returns_preview():
    mock_db = MagicMock()
    empty_scalars = SimpleNamespace(all=lambda: [])
    mock_db.execute = AsyncMock(return_value=SimpleNamespace(scalars=lambda: empty_scalars))
    app.dependency_overrides[get_db] = lambda: mock_db

    mock_ai = {
        "category_code": "FLOODING",
        "priority": "HIGH",
        "suggested_department_code": "CTN_DN",
        "summary_vi": "Đường ngập nước có xe máy di chuyển.",
        "hazard_warning": "Cẩn thận chết máy",
        "confidence": 0.95,
        "repair_steps": ["Khơi thông cống"],
        "repair_materials": ["Biển cảnh báo"],
        "privacy_boxes": [{"label": "plate", "box_2d": [600, 400, 800, 600]}],
    }

    try:
        with (
            patch("app.api.v1.endpoints.incidents._enforce_analyze_image_rate_limit", return_value=None),
            patch("app.api.v1.endpoints.incidents.classify_incident_image", new=AsyncMock(return_value=mock_ai)),
        ):
            async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                resp = await client.post(
                    "/api/v1/incidents/analyze-image",
                    files={"image": ("flood.jpg", _synthetic_jpeg_bytes(), "image/jpeg")},
                    data={"description": ""},
                )
        assert resp.status_code == 200
        body = resp.json()
        assert body["category_code"] == "FLOODING"
        assert body["is_blurred"] is True
        assert body["plates_detected"] >= 1
        assert body["anonymized_preview_base64"].startswith("data:image/jpeg;base64,")
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_add_incident_note_and_cancel_by_owner():
    owner = _make_user("CITIZEN")
    incident = _make_incident(owner.id, status="SUBMITTED")
    added: list[object] = []

    mock_db = MagicMock()
    mock_db.add.side_effect = added.append
    mock_db.commit = AsyncMock()

    app.dependency_overrides[get_current_user] = lambda: owner
    app.dependency_overrides[get_db] = lambda: mock_db

    try:
        with patch("app.api.v1.endpoints.incidents._resolve_incident", return_value=incident):
            async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                r_note = await client.post(
                    f"/api/v1/incidents/{incident.ticket_code}/notes",
                    json={"note": "Nước vừa dâng thêm"},
                )
                assert r_note.status_code == 200
                assert any(isinstance(x, IncidentHistory) and x.note == "Nước vừa dâng thêm" for x in added)

                r_cancel = await client.post(f"/api/v1/incidents/{incident.ticket_code}/cancel")
                assert r_cancel.status_code == 200
                assert r_cancel.json()["status"] == "REJECTED"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_integrations_health_endpoint_returns_live_status():
    mock_db = MagicMock()
    mock_db.execute = AsyncMock(return_value=SimpleNamespace(scalar=lambda: 6))
    app.dependency_overrides[get_db] = lambda: mock_db

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/health/integrations")
        assert resp.status_code == 200
        data = resp.json()
        assert data["gis_maps"]["postgis_ok"] is True
        assert data["gis_maps"]["active_zones"] == 6
        assert "ai_vision" in data and "messenger" in data
    finally:
        app.dependency_overrides.clear()
