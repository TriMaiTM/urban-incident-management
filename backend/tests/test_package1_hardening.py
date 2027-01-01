"""Focused regression tests for Package 1: Backend Hardening, Decree 13 Privacy, State Machine & Shifts."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from PIL import Image
from shapely.geometry import Point
from geoalchemy2.shape import from_shape

from app.api.deps import get_current_user, get_current_user_optional
from app.core.database import get_db
from app.main import app
from app.models.department import Department
from app.models.incident import Incident, IncidentHistory, IncidentMedia
from app.models.user import User
from app.services.trust_verifier import evaluate_incident_trust


def _make_jpeg_bytes(color: tuple[int, int, int] = (120, 150, 180)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=color)
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _fake_incident(
    *,
    status: str = "ASSIGNED",
    assigned_dept_id=None,
    assigned_tech_id=None,
    citizen_id=None,
    media=None,
    history=None,
    ai_raw=None,
    is_duplicate_of_id=None,
):
    now = datetime.now(timezone.utc)
    return Incident(
        id=uuid4(),
        ticket_code="DN-202612-PK01",
        title="Ngập úng đường Lê Duẩn",
        description="Ngập nước trước số 100",
        priority="HIGH",
        status=status,
        channel="WEB",
        citizen_id=citizen_id,
        citizen_contact="0905123456",
        assigned_department_id=assigned_dept_id,
        assigned_technician_id=assigned_tech_id,
        location=from_shape(Point(108.2208, 16.0611), srid=4326),
        address_text="100 Lê Duẩn, Hải Châu",
        district="Hải Châu",
        duplicate_count=0,
        is_duplicate_of_id=is_duplicate_of_id,
        ai_classification_raw=ai_raw or {},
        sla_due_at=now + timedelta(hours=12),
        created_at=now,
        updated_at=now,
        media=media or [],
        history=history or [],
    )


class _ScalarResult:
    def __init__(self, scalar=None, rows=None):
        self._scalar = scalar
        self._rows = rows or []

    def scalar_one_or_none(self):
        return self._scalar

    def scalar_one(self):
        return self._scalar

    def scalar(self):
        return self._scalar

    def scalars(self):
        return self

    def all(self):
        return self._rows


@pytest.mark.asyncio
async def test_field_units_uses_is_locked_not_is_active():
    dept = Department(
        id=uuid4(),
        code="CTN_DN",
        name="Công ty Thoát nước",
        level="UTILITY_COMPANY",
        contact_phone="02363821043",
    )
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(
        side_effect=[
            _ScalarResult(rows=[dept]),
            SimpleNamespace(all=lambda: [(dept.id, 2, 1)]),
            SimpleNamespace(all=lambda: [(dept.id, "IN_PROGRESS", 1)]),
        ]
    )

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            res = await client.get("/api/v1/departments/field-units")
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["crew_count"] == 2
    assert data[0]["on_shift_count"] == 1
    assert data[0]["status"] == "working"


@pytest.mark.asyncio
async def test_update_shift_persists_state():
    tech = User(
        id=uuid4(),
        email="tech.gtvt@danang.gov.vn",
        full_name="KTV Cầu Đường",
        auth_provider="LOCAL",
        role="TECHNICIAN",
        is_locked=False,
        is_on_shift=False,
        created_at=datetime.now(timezone.utc),
    )
    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock()
    mock_db.execute = AsyncMock(return_value=SimpleNamespace(scalar_one=lambda: 0))

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_user] = lambda: tech
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            res_on = await client.patch("/api/v1/auth/shift", json={"is_on_shift": True})
            assert res_on.status_code == 200
            assert res_on.json()["is_on_shift"] is True
            assert res_on.json()["shift_started_at"] is not None

            res_off = await client.patch("/api/v1/auth/shift", json={"is_on_shift": False})
            assert res_off.status_code == 200
            assert res_off.json()["is_on_shift"] is False
            assert res_off.json()["shift_started_at"] is None

            # Holding an active IN_PROGRESS ticket blocks clocking out
            tech.is_on_shift = True
            mock_db.execute = AsyncMock(return_value=SimpleNamespace(scalar_one=lambda: 1))
            res_blocked = await client.patch("/api/v1/auth/shift", json={"is_on_shift": False})
            assert res_blocked.status_code == 400
            assert "IN_PROGRESS" in res_blocked.json()["detail"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_public_incident_detail_strips_sensitive_exif_and_contact():
    inc_id = uuid4()
    now = datetime.now(timezone.utc)
    inc = _fake_incident(
        status="TRIAGED",
        citizen_id=uuid4(),
        media=[
            IncidentMedia(id=uuid4(), incident_id=inc_id, media_type="BEFORE_ORIGINAL", file_url="/uploads/private/orig.jpg", created_at=now),
            IncidentMedia(id=uuid4(), incident_id=inc_id, media_type="BEFORE_ANONYMIZED", file_url="/uploads/public/anon.jpg", created_at=now),
        ],
        ai_raw={
            "category_code": "FLOODING",
            "summary_vi": "Ngập nước",
            "exif_meta": {"exif_latitude": 16.06, "exif_longitude": 108.22},
            "image_sha256": "abc123",
            "privacy_boxes": [{"label": "face", "box_2d": [1, 2, 3, 4]}],
        },
    )
    inc.id = inc_id
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=_ScalarResult(scalar=inc))

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_user_optional] = lambda: None
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            res = await client.get(f"/api/v1/incidents/{inc.ticket_code}")
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 200
    body = res.json()
    assert body["citizen_contact"] is None
    assert not any(m["media_type"] == "BEFORE_ORIGINAL" for m in body["media"])
    assert "exif_meta" not in body["ai_classification_raw"]
    assert "image_sha256" not in body["ai_classification_raw"]
    assert "privacy_boxes" not in body["ai_classification_raw"]
    assert body["ai_classification_raw"]["summary_vi"] == "Ngập nước"


@pytest.mark.asyncio
async def test_ai_triage_does_not_overwrite_non_submitted_incident():
    from app.api.v1.endpoints.incidents import process_incident_ai_triage

    inc = _fake_incident(status="REJECTED")
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(
        side_effect=[
            _ScalarResult(rows=[]),  # categories
            _ScalarResult(rows=[]),  # departments
            _ScalarResult(scalar=inc),  # incident
        ]
    )
    mock_db.commit = AsyncMock()

    with (
        patch("app.api.v1.endpoints.incidents.anonymize_image"),
        patch(
            "app.api.v1.endpoints.incidents.classify_incident_image",
            new=AsyncMock(
                return_value={
                    "category_code": "FLOODING",
                    "priority": "HIGH",
                    "suggested_department_code": "CTN_DN",
                    "summary_vi": "Ngập nước",
                    "hazard_warning": None,
                    "confidence": 0.9,
                }
            ),
        ),
        patch("pathlib.Path.exists", return_value=False),
    ):
        await process_incident_ai_triage(inc.id, "missing.jpg", "desc", db_session=mock_db)

    assert inc.status == "REJECTED"
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_technician_return_to_ioc_requires_note_and_clears_assignee():
    dept_id = uuid4()
    tech = User(
        id=uuid4(),
        email="tech@danang.gov.vn",
        full_name="KTV CTN",
        auth_provider="LOCAL",
        role="TECHNICIAN",
        department_id=dept_id,
        is_locked=False,
        is_on_shift=True,
        created_at=datetime.now(timezone.utc),
    )
    inc = _fake_incident(status="IN_PROGRESS", assigned_dept_id=dept_id, assigned_tech_id=tech.id)
    def _fake_add(obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid4()

    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=_ScalarResult(scalar=inc))
    mock_db.add = MagicMock(side_effect=_fake_add)
    mock_db.commit = AsyncMock()

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_user] = lambda: tech
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            r_empty = await client.patch(
                f"/api/v1/incidents/{inc.id}/status",
                data={"to_status": "TRIAGED", "note": "   "},
            )
            assert r_empty.status_code == 400

            r_ok = await client.patch(
                f"/api/v1/incidents/{inc.id}/status",
                data={"to_status": "TRIAGED", "note": "Sai chuyên môn, vướng dây điện chiếu sáng"},
            )
            assert r_ok.status_code == 200
            assert r_ok.json()["status"] == "TRIAGED"
            assert inc.assigned_technician_id is None
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_reopened_incident_requires_new_after_proof_and_blocks_original_hash():
    from app.services.trust_verifier import compute_image_sha256

    dept_id = uuid4()
    tech = User(
        id=uuid4(),
        email="tech@danang.gov.vn",
        full_name="KTV",
        auth_provider="LOCAL",
        role="TECHNICIAN",
        department_id=dept_id,
        is_locked=False,
        is_on_shift=True,
        created_at=datetime.now(timezone.utc),
    )
    old_time = datetime.now(timezone.utc) - timedelta(hours=2)
    reopen_time = datetime.now(timezone.utc) - timedelta(minutes=10)
    orig_bytes = _make_jpeg_bytes((200, 10, 10))
    inc = _fake_incident(
        status="IN_PROGRESS",
        assigned_dept_id=dept_id,
        assigned_tech_id=tech.id,
        media=[
            IncidentMedia(
                id=uuid4(),
                media_type="AFTER_PROOF",
                file_url="/uploads/public/old_proof.jpg",
                created_at=old_time,
            )
        ],
        history=[
            IncidentHistory(
                id=uuid4(),
                from_status="RESOLVED",
                to_status="REOPENED",
                note="Chưa sạch",
                created_at=reopen_time,
            )
        ],
        ai_raw={"image_sha256": compute_image_sha256(orig_bytes)},
    )

    def _fake_add(obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid4()

    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=_ScalarResult(scalar=inc))
    mock_db.add = MagicMock(side_effect=_fake_add)
    mock_db.commit = AsyncMock()

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_user] = lambda: tech
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            r_no_new = await client.patch(
                f"/api/v1/incidents/{inc.id}/status",
                data={"to_status": "RESOLVED"},
            )
            assert r_no_new.status_code == 400

            r_reused = await client.patch(
                f"/api/v1/incidents/{inc.id}/status",
                data={"to_status": "RESOLVED"},
                files={"proof_image": ("orig.jpg", orig_bytes, "image/jpeg")},
            )
            assert r_reused.status_code == 400
            assert "không được trùng" in r_reused.json()["detail"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_vote_duplicate_rejects_closed_ticket():
    inc = _fake_incident(status="CLOSED")
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=_ScalarResult(scalar=inc))

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            res = await client.post(f"/api/v1/incidents/{inc.id}/vote-duplicate")
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 400


def test_trust_score_neutral_baseline_is_medium():
    res = evaluate_incident_trust(
        reporter_total_reports=0,
        reporter_verified_reports=0,
        reporter_rejected_reports=0,
        duplicate_count=0,
        exif_meta=None,
        duplicate_image_ticket=None,
        is_authentic_scene=None,
    )
    assert res["trust_score"] == 60
    assert res["trust_level"] == "MEDIUM"
