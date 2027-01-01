"""Automated tests for Facebook Messenger Webhook verification and endpoints."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from app.api.v1.endpoints.webhooks import (
    DANANG_OUT_OF_BOUNDS_MESSAGE,
    LOCATION_GUIDANCE_MESSAGE,
)
from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.incident import Incident, IncidentHistory, IncidentMedia
from app.services.messenger import messenger_session_manager


class MockResult:
    """Mock query result supporting scalar_one_or_none and all operations."""

    def __init__(self, data: object = None) -> None:
        self._data = data

    def scalar_one_or_none(self) -> object:
        return self._data

    def scalars(self) -> "MockResult":
        return self

    def all(self) -> list[object]:
        if self._data is None:
            return []
        if isinstance(self._data, list):
            return self._data
        return [self._data]


class MockAsyncSession:
    """Mock async database session avoiding live Docker DB dependencies."""

    def __init__(self) -> None:
        self.added: list[object] = []
        self.committed = False
        self.zone_id: str | None = "DANANG_CORE"

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def add_all(self, objs: list[object]) -> None:
        self.added.extend(objs)

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        pass

    async def execute(self, stmt: object, *args: object, **kwargs: object) -> MockResult:
        stmt_str = str(stmt).lower()
        if "system_zones" in stmt_str:
            return MockResult(self.zone_id)
        if "incidents" in stmt_str and "ticket_code" in stmt_str:
            return MockResult(None)
        return MockResult(None)


@pytest.fixture
def mock_db_session() -> MockAsyncSession:
    return MockAsyncSession()


@pytest.fixture(autouse=True)
def clean_messenger_state(
    mock_db_session: MockAsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    messenger_session_manager._sessions.clear()
    messenger_session_manager.clear_rate_limits()
    app.dependency_overrides[get_db] = lambda: mock_db_session

    private_dir = tmp_path / "uploads" / "private"
    public_dir = tmp_path / "uploads" / "public"
    private_dir.mkdir(parents=True, exist_ok=True)
    public_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        "app.api.v1.endpoints.webhooks._get_upload_dirs",
        lambda: (private_dir, public_dir),
    )

    yield

    app.dependency_overrides.clear()
    messenger_session_manager._sessions.clear()
    messenger_session_manager.clear_rate_limits()


@pytest.mark.asyncio
async def test_webhook_verification_success(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify webhook responds with challenge when mode and token match."""
    monkeypatch.setattr(settings, "FACEBOOK_VERIFY_TOKEN", "danang_verify_secret_2026")

    response = await client.get(
        "/api/v1/webhooks/facebook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "danang_verify_secret_2026",
            "hub.challenge": "11582012",
        },
    )

    assert response.status_code == 200
    assert response.text == "11582012"
    assert response.headers["content-type"].startswith("text/plain")


@pytest.mark.asyncio
async def test_webhook_verification_invalid_token(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify webhook returns 403 Forbidden when verify token does not match."""
    monkeypatch.setattr(settings, "FACEBOOK_VERIFY_TOKEN", "danang_verify_secret_2026")

    response = await client.get(
        "/api/v1/webhooks/facebook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong_token_value",
            "hub.challenge": "11582012",
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Xác minh Webhook thất bại. Token không hợp lệ."


@pytest.mark.asyncio
async def test_webhook_verification_invalid_mode(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify webhook returns 403 Forbidden when hub.mode is not 'subscribe'."""
    monkeypatch.setattr(settings, "FACEBOOK_VERIFY_TOKEN", "danang_verify_secret_2026")

    response = await client.get(
        "/api/v1/webhooks/facebook",
        params={
            "hub.mode": "unsubscribe",
            "hub.verify_token": "danang_verify_secret_2026",
            "hub.challenge": "11582012",
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Xác minh Webhook thất bại. Token không hợp lệ."


@pytest.mark.asyncio
async def test_webhook_verification_missing_params(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify webhook returns 403 Forbidden when required query parameters are missing."""
    monkeypatch.setattr(settings, "FACEBOOK_VERIFY_TOKEN", "danang_verify_secret_2026")

    # Missing all parameters
    res_none = await client.get("/api/v1/webhooks/facebook")
    assert res_none.status_code == 403

    # Missing hub.mode
    res_no_mode = await client.get(
        "/api/v1/webhooks/facebook",
        params={
            "hub.verify_token": "danang_verify_secret_2026",
            "hub.challenge": "11582012",
        },
    )
    assert res_no_mode.status_code == 403

    # Missing hub.verify_token
    res_no_token = await client.get(
        "/api/v1/webhooks/facebook",
        params={
            "hub.mode": "subscribe",
            "hub.challenge": "11582012",
        },
    )
    assert res_no_token.status_code == 403


@pytest.mark.asyncio
async def test_webhook_verification_empty_server_token(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify webhook returns 403 Forbidden if server verify token is empty/unconfigured."""
    monkeypatch.setattr(settings, "FACEBOOK_VERIFY_TOKEN", "")

    response = await client.get(
        "/api/v1/webhooks/facebook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "",
            "hub.challenge": "11582012",
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Xác minh Webhook thất bại. Token không hợp lệ."


@pytest.mark.asyncio
async def test_webhook_verification_challenge_empty_fallback(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify webhook responds with empty body when challenge is omitted."""
    monkeypatch.setattr(settings, "FACEBOOK_VERIFY_TOKEN", "danang_verify_secret_2026")

    response = await client.get(
        "/api/v1/webhooks/facebook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "danang_verify_secret_2026",
        },
    )

    assert response.status_code == 200
    assert response.text == ""
    assert response.headers["content-type"].startswith("text/plain")


@pytest.mark.asyncio
async def test_webhook_post_not_a_page_object(client: httpx.AsyncClient) -> None:
    """Verify webhook rejects non-page objects with 200 NOT_A_PAGE."""
    response = await client.post(
        "/api/v1/webhooks/facebook",
        json={"object": "user", "entry": []},
    )
    assert response.status_code == 200
    assert response.text == "NOT_A_PAGE"


@pytest.mark.asyncio
async def test_webhook_post_text_only_sends_guidance(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify sending only text prompts user with guidance message."""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)

    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_user_guidance"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_txt_1",
                            "text": "Xin chào hệ thống",
                        },
                    }
                ],
            }
        ],
    }

    response = await client.post("/api/v1/webhooks/facebook", json=payload)
    assert response.status_code == 200
    assert response.text == "EVENT_RECEIVED"

    mock_send.assert_awaited_once_with(
        "psid_user_guidance",
        LOCATION_GUIDANCE_MESSAGE,
        quick_replies=[
            ("Tra cứu mã phiếu", "TRACK_TICKET"),
            ("Hủy phiên", "CANCEL_SESSION"),
        ],
    )
    session = messenger_session_manager.get_session("psid_user_guidance")
    assert session is not None
    assert session.text == "Xin chào hệ thống"


@pytest.mark.asyncio
async def test_webhook_post_image_first_then_location(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify multi-step flow: citizen sends image first, then sends GPS location at Dragon Bridge."""
    mock_send = AsyncMock(return_value=True)
    mock_download = AsyncMock(return_value=b"fake-image-bytes-danang")
    mock_triage = AsyncMock()

    def _mock_anonymize(in_path: Path | str, out_path: Path | str, **kwargs: object) -> dict[str, object]:
        Path(out_path).write_bytes(b"blurred-image-bytes")
        return {
            "faces_detected": 1,
            "plates_detected": 0,
            "total_anonymized": 1,
            "output_path": str(out_path),
            "is_blurred": True,
        }

    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.download_image_bytes", mock_download)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.anonymize_image", _mock_anonymize)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.process_incident_ai_triage", mock_triage)

    # Step 1: Citizen sends incident photo
    image_payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_dragon_bridge"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_img_1",
                            "text": "Mặt cầu Rồng bị bong tróc nhựa đường",
                            "attachments": [
                                {
                                    "type": "image",
                                    "payload": {
                                        "url": "https://cdn.fbsbx.com/v/dragon_bridge.jpg"
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    res_step1 = await client.post("/api/v1/webhooks/facebook", json=image_payload)
    assert res_step1.status_code == 200
    assert res_step1.text == "EVENT_RECEIVED"

    # Verify guidance asking for location
    mock_send.assert_awaited_with(
        "psid_dragon_bridge",
        LOCATION_GUIDANCE_MESSAGE,
        quick_replies=[
            ("Tra cứu mã phiếu", "TRACK_TICKET"),
            ("Hủy phiên", "CANCEL_SESSION"),
        ],
    )
    session_step1 = messenger_session_manager.get_session("psid_dragon_bridge")
    assert session_step1 is not None
    assert session_step1.image_url == "https://cdn.fbsbx.com/v/dragon_bridge.jpg"
    assert session_step1.text == "Mặt cầu Rồng bị bong tróc nhựa đường"
    assert session_step1.lat is None
    assert len(mock_db_session.added) == 0

    # Step 2: Citizen shares Dragon Bridge GPS (lat=16.0611, long=108.2208)
    location_payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_dragon_bridge"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_loc_1",
                            "attachments": [
                                {
                                    "type": "location",
                                    "payload": {
                                        "coordinates": {
                                            "lat": 16.0611,
                                            "long": 108.2208,
                                        }
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    res_step2 = await client.post("/api/v1/webhooks/facebook", json=location_payload)
    assert res_step2.status_code == 200
    assert res_step2.text == "EVENT_RECEIVED"

    # Verify download and anonymization were executed
    mock_download.assert_awaited_once_with("https://cdn.fbsbx.com/v/dragon_bridge.jpg")

    # Verify Incident creation in database
    incident = next((o for o in mock_db_session.added if isinstance(o, Incident)), None)
    assert incident is not None
    assert incident.channel == "MESSENGER"
    assert incident.ticket_code.startswith("DN-")
    assert len(incident.ticket_code) == 14  # DN-YYYYMM-XXXX: 3 + 6 + 1 + 4 = 14
    assert incident.citizen_contact == "FB_PSID:psid_dragon_bridge"
    assert incident.description == "Mặt cầu Rồng bị bong tróc nhựa đường"
    assert incident.priority == "NORMAL"
    assert incident.status == "SUBMITTED"
    assert incident.address_text == "DANANG_CORE, Đà Nẵng"
    assert mock_db_session.committed is True

    # Verify Media records
    media_items = [o for o in mock_db_session.added if isinstance(o, IncidentMedia)]
    assert len(media_items) == 2
    orig_media = next(m for m in media_items if m.media_type == "BEFORE_ORIGINAL")
    anon_media = next(m for m in media_items if m.media_type == "BEFORE_ANONYMIZED")
    assert orig_media.file_url.endswith("_orig_messenger.jpg")
    assert anon_media.file_url.startswith("/uploads/public/")
    assert anon_media.file_url.endswith("_anon_messenger.jpg")

    # Verify History record
    history = next((o for o in mock_db_session.added if isinstance(o, IncidentHistory)), None)
    assert history is not None
    assert history.from_status is None
    assert history.to_status == "SUBMITTED"

    # Verify background task was queued
    mock_triage.assert_called_once()
    assert mock_triage.call_args.kwargs["incident_id"] == incident.id
    assert mock_triage.call_args.kwargs["description"] == incident.description

    # Verify success confirmation message sent to citizen
    last_call = mock_send.await_args_list[-1]
    assert last_call.args[0] == "psid_dragon_bridge"
    assert f"Mã tra cứu: {incident.ticket_code}" in last_call.args[1]
    assert last_call.kwargs["buttons"][0]["payload"] == f"TRACK:{incident.ticket_code}"

    # Verify session is cleaned up
    assert messenger_session_manager.get_session("psid_dragon_bridge") is None


@pytest.mark.asyncio
async def test_webhook_post_location_first_then_image(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify flow when citizen shares GPS location first, then sends photo."""
    mock_send = AsyncMock(return_value=True)
    mock_download = AsyncMock(return_value=b"fake-image-bytes-location-first")
    mock_triage = AsyncMock()

    def _mock_anonymize(in_path: Path | str, out_path: Path | str, **kwargs: object) -> dict[str, object]:
        Path(out_path).write_bytes(b"blurred-image-bytes")
        return {
            "faces_detected": 0,
            "plates_detected": 0,
            "total_anonymized": 0,
            "output_path": str(out_path),
            "is_blurred": False,
        }

    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.download_image_bytes", mock_download)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.anonymize_image", _mock_anonymize)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.process_incident_ai_triage", mock_triage)

    # Step 1: Send location first
    loc_payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_loc_first"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_loc_first",
                            "attachments": [
                                {
                                    "type": "location",
                                    "payload": {
                                        "coordinates": {
                                            "lat": 16.0611,
                                            "long": 108.2208,
                                        }
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    res1 = await client.post("/api/v1/webhooks/facebook", json=loc_payload)
    assert res1.status_code == 200
    mock_send.assert_awaited_with(
        "psid_loc_first",
        "Đã nhận vị trí tại DANANG_CORE, Đà Nẵng. Bạn gửi giúp 1 ảnh hiện trường để bên mình kiểm tra nhé.",
        quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
    )
    session = messenger_session_manager.get_session("psid_loc_first")
    assert session is not None
    assert session.lat == 16.0611
    assert session.long == 108.2208
    assert session.image_url is None
    assert len(mock_db_session.added) == 0

    # Step 2: Send image afterwards
    img_payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_loc_first"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_img_second",
                            "text": "Cây đổ chắn đường Bạch Đằng",
                            "attachments": [
                                {
                                    "type": "image",
                                    "payload": {
                                        "url": "https://cdn.fbsbx.com/v/fallen_tree.jpg"
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    res2 = await client.post("/api/v1/webhooks/facebook", json=img_payload)
    assert res2.status_code == 200
    incident = next((o for o in mock_db_session.added if isinstance(o, Incident)), None)
    assert incident is not None
    assert incident.channel == "MESSENGER"
    assert incident.ticket_code.startswith("DN-")
    assert incident.description == "Cây đổ chắn đường Bạch Đằng"
    assert mock_db_session.committed is True
    assert messenger_session_manager.get_session("psid_loc_first") is None


@pytest.mark.asyncio
async def test_webhook_post_location_out_of_bounds_geofence(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify rejection when citizen shares GPS location outside Da Nang (e.g. Hanoi)."""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)

    # Set mock DB zone lookup to None (out of bounds)
    mock_db_session.zone_id = None

    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_hanoi_user"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_hanoi",
                            "attachments": [
                                {
                                    "type": "location",
                                    "payload": {
                                        "coordinates": {
                                            "lat": 21.0285,
                                            "long": 105.8542,
                                        }
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    response = await client.post("/api/v1/webhooks/facebook", json=payload)
    assert response.status_code == 200
    assert response.text == "EVENT_RECEIVED"

    mock_send.assert_awaited_once_with(
        "psid_hanoi_user",
        DANANG_OUT_OF_BOUNDS_MESSAGE,
        quick_replies=[("Báo sự cố mới", "REPORT_NEW")],
    )
    assert messenger_session_manager.get_session("psid_hanoi_user") is None
    assert len(mock_db_session.added) == 0


@pytest.mark.asyncio
async def test_webhook_post_non_message_item_ignored(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify delivery receipts or items without message object are safely ignored."""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)

    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_receipt"},
                        "recipient": {"id": "page_id_101"},
                        "message": None,
                    }
                ],
            }
        ],
    }

    response = await client.post("/api/v1/webhooks/facebook", json=payload)
    assert response.status_code == 200
    assert response.text == "EVENT_RECEIVED"
    mock_send.assert_not_called()


def test_webhook_session_expiration_cleanup() -> None:
    """Verify cleanup of expired Messenger sessions older than 15 minutes."""
    psid_expired = "psid_expired_1"
    psid_active = "psid_active_2"

    session_exp = messenger_session_manager.get_or_create_session(psid_expired)
    session_exp.updated_at = datetime.now(timezone.utc) - timedelta(minutes=16)

    session_act = messenger_session_manager.get_or_create_session(psid_active)
    session_act.updated_at = datetime.now(timezone.utc) - timedelta(minutes=5)

    purged = messenger_session_manager.cleanup_expired_sessions(ttl_seconds=900)
    assert purged == 1
    assert messenger_session_manager.get_session(psid_expired) is None
    assert messenger_session_manager.get_session(psid_active) is not None


@pytest.mark.asyncio
async def test_webhook_post_text_raw_coordinates_danang(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify flow when citizen types raw coordinates '16.0611, 108.2208', then sends image."""
    mock_send = AsyncMock(return_value=True)
    mock_download = AsyncMock(return_value=b"fake-image-bytes-raw-coords")
    mock_triage = AsyncMock()

    def _mock_anonymize(in_path: Path | str, out_path: Path | str, **kwargs: object) -> dict[str, object]:
        Path(out_path).write_bytes(b"blurred-image-bytes")
        return {
            "faces_detected": 0,
            "plates_detected": 0,
            "total_anonymized": 0,
            "output_path": str(out_path),
            "is_blurred": False,
        }

    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.download_image_bytes", mock_download)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.anonymize_image", _mock_anonymize)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.process_incident_ai_triage", mock_triage)

    # Step 1: Citizen sends raw coordinates
    payload_coords = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_raw_coords"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_raw_1",
                            "text": "16.0611, 108.2208",
                        },
                    }
                ],
            }
        ],
    }

    res1 = await client.post("/api/v1/webhooks/facebook", json=payload_coords)
    assert res1.status_code == 200
    mock_send.assert_awaited_with(
        "psid_raw_coords",
        "Đã nhận vị trí tại DANANG_CORE, Đà Nẵng. Bạn gửi giúp 1 ảnh hiện trường để bên mình kiểm tra nhé.",
        quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
    )
    session = messenger_session_manager.get_session("psid_raw_coords")
    assert session is not None
    assert session.lat == 16.0611
    assert session.long == 108.2208
    assert session.image_url is None
    assert len(mock_db_session.added) == 0

    # Step 2: Citizen sends photo
    payload_image = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_raw_coords"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_raw_2",
                            "text": "Sạt lở bờ kè sông Hàn",
                            "attachments": [
                                {
                                    "type": "image",
                                    "payload": {
                                        "url": "https://cdn.fbsbx.com/v/landslide.jpg"
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    res2 = await client.post("/api/v1/webhooks/facebook", json=payload_image)
    assert res2.status_code == 200
    incident = next((o for o in mock_db_session.added if isinstance(o, Incident)), None)
    assert incident is not None
    assert incident.channel == "MESSENGER"
    assert incident.ticket_code.startswith("DN-")
    assert incident.description == "Sạt lở bờ kè sông Hàn"
    assert incident.address_text == "DANANG_CORE, Đà Nẵng"
    assert mock_db_session.committed is True
    assert messenger_session_manager.get_session("psid_raw_coords") is None


@pytest.mark.asyncio
async def test_webhook_post_text_apple_maps_link(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify flow when citizen pastes Apple Maps link, then sends image."""
    mock_send = AsyncMock(return_value=True)
    mock_download = AsyncMock(return_value=b"fake-image-bytes-apple-maps")
    mock_triage = AsyncMock()

    def _mock_anonymize(in_path: Path | str, out_path: Path | str, **kwargs: object) -> dict[str, object]:
        Path(out_path).write_bytes(b"blurred-image-bytes")
        return {
            "faces_detected": 0,
            "plates_detected": 0,
            "total_anonymized": 0,
            "output_path": str(out_path),
            "is_blurred": False,
        }

    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.download_image_bytes", mock_download)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.anonymize_image", _mock_anonymize)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.process_incident_ai_triage", mock_triage)

    # Step 1: Send Apple Maps link
    payload_link = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_apple_link"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_apple_1",
                            "text": "Xem vị trí: https://maps.apple.com/?ll=16.0611,108.2208",
                        },
                    }
                ],
            }
        ],
    }

    res1 = await client.post("/api/v1/webhooks/facebook", json=payload_link)
    assert res1.status_code == 200
    mock_send.assert_awaited_with(
        "psid_apple_link",
        "Đã nhận vị trí tại DANANG_CORE, Đà Nẵng. Bạn gửi giúp 1 ảnh hiện trường để bên mình kiểm tra nhé.",
        quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
    )
    session = messenger_session_manager.get_session("psid_apple_link")
    assert session is not None
    assert session.lat == 16.0611
    assert session.long == 108.2208

    # Step 2: Send photo
    payload_image = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_apple_link"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_apple_2",
                            "attachments": [
                                {
                                    "type": "image",
                                    "payload": {
                                        "url": "https://cdn.fbsbx.com/v/apple_img.jpg"
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    res2 = await client.post("/api/v1/webhooks/facebook", json=payload_image)
    assert res2.status_code == 200
    incident = next((o for o in mock_db_session.added if isinstance(o, Incident)), None)
    assert incident is not None
    assert incident.channel == "MESSENGER"
    assert incident.ticket_code.startswith("DN-")
    assert mock_db_session.committed is True
    assert messenger_session_manager.get_session("psid_apple_link") is None


@pytest.mark.asyncio
async def test_webhook_post_text_google_maps_link(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify flow when citizen pastes Google Maps link, then sends image."""
    mock_send = AsyncMock(return_value=True)
    mock_download = AsyncMock(return_value=b"fake-image-bytes-google-maps")
    mock_triage = AsyncMock()

    def _mock_anonymize(in_path: Path | str, out_path: Path | str, **kwargs: object) -> dict[str, object]:
        Path(out_path).write_bytes(b"blurred-image-bytes")
        return {
            "faces_detected": 0,
            "plates_detected": 0,
            "total_anonymized": 0,
            "output_path": str(out_path),
            "is_blurred": False,
        }

    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.download_image_bytes", mock_download)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.anonymize_image", _mock_anonymize)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.process_incident_ai_triage", mock_triage)

    # Step 1: Send Google Maps link
    payload_link = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_google_link"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_google_1",
                            "text": "Link định vị: https://www.google.com/maps?q=16.0611,108.2208",
                        },
                    }
                ],
            }
        ],
    }

    res1 = await client.post("/api/v1/webhooks/facebook", json=payload_link)
    assert res1.status_code == 200
    mock_send.assert_awaited_with(
        "psid_google_link",
        "Đã nhận vị trí tại DANANG_CORE, Đà Nẵng. Bạn gửi giúp 1 ảnh hiện trường để bên mình kiểm tra nhé.",
        quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
    )
    session = messenger_session_manager.get_session("psid_google_link")
    assert session is not None
    assert session.lat == 16.0611
    assert session.long == 108.2208

    # Step 2: Send photo
    payload_image = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_google_link"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_google_2",
                            "attachments": [
                                {
                                    "type": "image",
                                    "payload": {
                                        "url": "https://cdn.fbsbx.com/v/google_img.jpg"
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    res2 = await client.post("/api/v1/webhooks/facebook", json=payload_image)
    assert res2.status_code == 200
    incident = next((o for o in mock_db_session.added if isinstance(o, Incident)), None)
    assert incident is not None
    assert incident.channel == "MESSENGER"
    assert incident.ticket_code.startswith("DN-")
    assert mock_db_session.committed is True
    assert messenger_session_manager.get_session("psid_google_link") is None


@pytest.mark.asyncio
async def test_webhook_post_text_coordinates_out_of_bounds(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify rejection when citizen texts coordinates outside Da Nang (e.g. Hanoi)."""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)

    mock_db_session.zone_id = None

    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_hanoi_text"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_hanoi_1",
                            "text": "21.0285, 105.8542",
                        },
                    }
                ],
            }
        ],
    }

    response = await client.post("/api/v1/webhooks/facebook", json=payload)
    assert response.status_code == 200
    assert response.text == "EVENT_RECEIVED"

    mock_send.assert_awaited_once_with(
        "psid_hanoi_text",
        DANANG_OUT_OF_BOUNDS_MESSAGE,
        quick_replies=[("Báo sự cố mới", "REPORT_NEW")],
    )
    assert messenger_session_manager.get_session("psid_hanoi_text") is None
    assert len(mock_db_session.added) == 0


@pytest.mark.asyncio
async def test_webhook_post_attachment_url_contains_coordinates(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify citizen sharing map link via attachment payload url (e.g. fallback type)."""
    mock_send = AsyncMock(return_value=True)
    mock_download = AsyncMock(return_value=b"fake-image-bytes-attachment-url")
    mock_triage = AsyncMock()

    def _mock_anonymize(in_path: Path | str, out_path: Path | str, **kwargs: object) -> dict[str, object]:
        Path(out_path).write_bytes(b"blurred-image-bytes")
        return {
            "faces_detected": 0,
            "plates_detected": 0,
            "total_anonymized": 0,
            "output_path": str(out_path),
            "is_blurred": False,
        }

    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.download_image_bytes", mock_download)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.anonymize_image", _mock_anonymize)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.process_incident_ai_triage", mock_triage)

    # Step 1: Attachment with Apple Maps URL
    payload_att = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_att_url"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_att_1",
                            "attachments": [
                                {
                                    "type": "fallback",
                                    "payload": {
                                        "url": "https://maps.apple.com/?ll=16.0611,108.2208",
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    res1 = await client.post("/api/v1/webhooks/facebook", json=payload_att)
    assert res1.status_code == 200
    mock_send.assert_awaited_with(
        "psid_att_url",
        "Đã nhận vị trí tại DANANG_CORE, Đà Nẵng. Bạn gửi giúp 1 ảnh hiện trường để bên mình kiểm tra nhé.",
        quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
    )
    session = messenger_session_manager.get_session("psid_att_url")
    assert session is not None
    assert session.lat == 16.0611
    assert session.long == 108.2208

    # Step 2: Send photo to complete
    payload_image = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_att_url"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_att_2",
                            "attachments": [
                                {
                                    "type": "image",
                                    "payload": {
                                        "url": "https://cdn.fbsbx.com/v/photo_att.jpg"
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    res2 = await client.post("/api/v1/webhooks/facebook", json=payload_image)
    assert res2.status_code == 200
    incident = next((o for o in mock_db_session.added if isinstance(o, Incident)), None)
    assert incident is not None
    assert incident.channel == "MESSENGER"
    assert incident.ticket_code.startswith("DN-")
    assert mock_db_session.committed is True
    assert messenger_session_manager.get_session("psid_att_url") is None


@pytest.mark.asyncio
async def test_webhook_post_text_after_location_missing_image(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify prompt when citizen has sent location, then sends text without image."""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)

    session = messenger_session_manager.get_or_create_session("psid_loc_no_img")
    session.lat = 16.0611
    session.long = 108.2208

    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_loc_no_img"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_desc_only",
                            "text": "Mô tả: nắp cống bị vỡ ở đầu đường",
                        },
                    }
                ],
            }
        ],
    }

    response = await client.post("/api/v1/webhooks/facebook", json=payload)
    assert response.status_code == 200
    mock_send.assert_awaited_once_with(
        "psid_loc_no_img",
        "Bên mình đã ghi nhận vị trí rồi ạ. Bạn gửi thêm 1 ảnh hiện trường để hoàn tất nhé.",
        quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
    )
    assert len(mock_db_session.added) == 0


@pytest.mark.asyncio
async def test_webhook_post_attachment_url_out_of_bounds(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify rejection when map link in attachment is outside Da Nang."""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)
    mock_db_session.zone_id = None

    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_att_oob"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_att_oob",
                            "attachments": [
                                {
                                    "type": "fallback",
                                    "payload": {
                                        "url": "https://maps.apple.com/?ll=21.0285,105.8542",
                                    },
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }

    response = await client.post("/api/v1/webhooks/facebook", json=payload)
    assert response.status_code == 200
    mock_send.assert_awaited_once_with(
        "psid_att_oob",
        DANANG_OUT_OF_BOUNDS_MESSAGE,
        quick_replies=[("Báo sự cố mới", "REPORT_NEW")],
    )
    assert messenger_session_manager.get_session("psid_att_oob") is None


@pytest.mark.asyncio
async def test_webhook_postback_get_started_and_cancel(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify GET_STARTED and CANCEL_SESSION postbacks respond with quick replies."""
    from app.api.v1.endpoints.webhooks import WELCOME_MESSAGE

    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)

    messenger_session_manager.update_text("psid_pb", "draft note")
    payload_start = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_pb"},
                        "recipient": {"id": "page_id_101"},
                        "postback": {"title": "Bắt đầu", "payload": "GET_STARTED"},
                    }
                ],
            }
        ],
    }
    res = await client.post("/api/v1/webhooks/facebook", json=payload_start)
    assert res.status_code == 200
    assert messenger_session_manager.get_session("psid_pb") is None
    mock_send.assert_awaited_with(
        "psid_pb",
        WELCOME_MESSAGE,
        quick_replies=[
            ("Hướng dẫn vị trí", "GUIDE_LOCATION"),
            ("Tra cứu mã phiếu", "TRACK_TICKET"),
        ],
    )

    messenger_session_manager.update_text("psid_pb", "draft 2")
    payload_cancel = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_pb"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_qr_1",
                            "text": "Hủy phiên",
                            "quick_reply": {"payload": "CANCEL_SESSION"},
                        },
                    }
                ],
            }
        ],
    }
    res_cancel = await client.post("/api/v1/webhooks/facebook", json=payload_cancel)
    assert res_cancel.status_code == 200
    assert messenger_session_manager.get_session("psid_pb") is None
    assert "đã hủy phiên" in mock_send.await_args.args[1].lower()


@pytest.mark.asyncio
async def test_webhook_ticket_code_lookup_replies_with_status(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify texting a ticket code DN-YYYYMM-XXXX looks up live status."""
    from types import SimpleNamespace
    from app.services.messenger import extract_ticket_code

    assert extract_ticket_code("xem giúp mình phiếu dn-202701-h9me nhé") == "DN-202701-H9ME"
    assert extract_ticket_code("xin chào") is None

    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)

    fake_incident = SimpleNamespace(
        ticket_code="DN-202701-H9ME",
        status="TRIAGED",
        title="Ngập úng: Nước ngập sâu trên đường",
        address_text="Đường Võ Nguyên Giáp, Ngũ Hành Sơn, Đà Nẵng",
        district="Ngũ Hành Sơn",
        assigned_department=SimpleNamespace(name="Công ty Thoát nước"),
        sla_due_at=datetime(2027, 1, 2, 6, 52, tzinfo=timezone.utc),
    )

    async def fake_execute(_stmt):
        return SimpleNamespace(scalar_one_or_none=lambda: fake_incident)

    monkeypatch.setattr(mock_db_session, "execute", fake_execute)

    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_track"},
                        "recipient": {"id": "page_id_101"},
                        "message": {"mid": "mid_track_1", "text": "DN-202701-H9ME"},
                    }
                ],
            }
        ],
    }
    res = await client.post("/api/v1/webhooks/facebook", json=payload)
    assert res.status_code == 200
    msg_sent = mock_send.await_args.args[1]
    assert "DN-202701-H9ME" in msg_sent
    assert "Đã phân loại" in msg_sent
    assert "Công ty Thoát nước" in msg_sent
    assert mock_send.await_args.kwargs["quick_replies"][0] == (
        "Cập nhật lại",
        "TRACK:DN-202701-H9ME",
    )


@pytest.mark.asyncio
async def test_send_facebook_message_supports_buttons_and_quick_replies() -> None:
    """Verify Graph API payload includes button template and quick_replies."""
    from app.services.messenger import send_facebook_message

    captured: dict[str, object] = {}

    class FakeClient:
        async def post(self, url, json=None, params=None):
            captured["url"] = url
            captured["json"] = json
            return httpx.Response(200, json={"message_id": "mid_ok"})

    ok = await send_facebook_message(
        "psid_btn",
        "Đã tiếp nhận phiếu DN-202701-ABCD",
        page_token="tok_test",
        client=FakeClient(),  # type: ignore[arg-type]
        buttons=[{"type": "postback", "title": "Xem tiến độ", "payload": "TRACK:DN-202701-ABCD"}],
        quick_replies=[("Báo sự cố mới", "REPORT_NEW")],
    )
    assert ok is True
    body = captured["json"]
    assert isinstance(body, dict)
    msg = body["message"]
    assert msg["attachment"]["type"] == "template"
    assert msg["attachment"]["payload"]["template_type"] == "button"
    assert msg["attachment"]["payload"]["buttons"][0]["payload"] == "TRACK:DN-202701-ABCD"
    assert msg["quick_replies"][0] == {
        "content_type": "text",
        "title": "Báo sự cố mới",
        "payload": "REPORT_NEW",
    }


@pytest.mark.asyncio
async def test_webhook_address_geocoding_confirm_and_create(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify free-form Da Nang street address triggers confirmation and creates ticket after CONFIRM_LOC."""
    from app.services.messenger import looks_like_danang_address

    assert looks_like_danang_address("120 Điện Biên Phủ, Thanh Khê") is True
    assert looks_like_danang_address("đường Nguyễn Văn Linh") is True
    assert looks_like_danang_address("xin chào") is False
    assert looks_like_danang_address("ok") is False

    mock_send = AsyncMock(return_value=True)
    mock_download = AsyncMock(return_value=b"fake-img-addr-bytes")
    mock_triage = AsyncMock()
    mock_forward = AsyncMock(return_value=(16.0655, 108.1985, "120 Điện Biên Phủ, Thanh Khê, Đà Nẵng"))

    def _mock_anonymize(in_path: Path | str, out_path: Path | str, **kwargs: object) -> dict[str, object]:
        Path(out_path).write_bytes(b"blurred-img-addr-bytes")
        return {"faces_detected": 0, "plates_detected": 0, "total_anonymized": 0, "output_path": str(out_path), "is_blurred": False}

    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.download_image_bytes", mock_download)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.anonymize_image", _mock_anonymize)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.process_incident_ai_triage", mock_triage)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.forward_geocode_danang", mock_forward)

    # User already sent image first
    messenger_session_manager.update_image("psid_addr", "https://cdn.fbsbx.com/v/pothole.jpg")

    # Step 1: User texts street address
    addr_payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_addr"},
                        "recipient": {"id": "page_id_101"},
                        "message": {"mid": "mid_addr_1", "text": "120 Điện Biên Phủ, Thanh Khê"},
                    }
                ],
            }
        ],
    }
    res1 = await client.post("/api/v1/webhooks/facebook", json=addr_payload)
    assert res1.status_code == 200
    assert "Có phải vị trí sự cố ở 120 Điện Biên Phủ, Thanh Khê, Đà Nẵng không ạ?" in mock_send.await_args.args[1]
    assert mock_send.await_args.kwargs["quick_replies"] == [
        ("Đúng rồi", "CONFIRM_LOC"),
        ("Nhập lại vị trí", "RETRY_LOC"),
    ]
    assert len(mock_db_session.added) == 0

    # Step 2: User taps "Đúng rồi" -> ticket created with real SHA-256 & EXIF metadata
    confirm_payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_addr"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_addr_2",
                            "text": "Đúng rồi",
                            "quick_reply": {"payload": "CONFIRM_LOC"},
                        },
                    }
                ],
            }
        ],
    }
    res2 = await client.post("/api/v1/webhooks/facebook", json=confirm_payload)
    assert res2.status_code == 200
    incident = next((o for o in mock_db_session.added if isinstance(o, Incident)), None)
    assert incident is not None
    assert incident.address_text == "120 Điện Biên Phủ, Thanh Khê, Đà Nẵng"
    assert isinstance(incident.ai_classification_raw, dict)
    assert len(incident.ai_classification_raw["image_sha256"]) == 64
    assert isinstance(incident.ai_classification_raw["exif_meta"], dict)


@pytest.mark.asyncio
async def test_webhook_rate_limit_blocks_fourth_ticket(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify per-PSID rate limit rejects the 4th ticket within 10 minutes."""
    mock_send = AsyncMock(return_value=True)
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)

    for _ in range(3):
        messenger_session_manager.record_ticket_submission("psid_spam")

    messenger_session_manager.update_image("psid_spam", "https://cdn.fbsbx.com/v/spam.jpg")
    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_spam"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_spam",
                            "attachments": [
                                {"type": "location", "payload": {"coordinates": {"lat": 16.0611, "long": 108.2208}}}
                            ],
                        },
                    }
                ],
            }
        ],
    }
    res = await client.post("/api/v1/webhooks/facebook", json=payload)
    assert res.status_code == 200
    assert "khá nhiều phản ánh" in mock_send.await_args.args[1]
    assert messenger_session_manager.get_session("psid_spam") is None


@pytest.mark.asyncio
async def test_webhook_50m_spatial_dedup_increments_existing_incident(
    client: httpx.AsyncClient,
    mock_db_session: MockAsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify nearby open incident within 50m increments duplicate_count instead of creating a new ticket."""
    mock_send = AsyncMock(return_value=True)
    existing = Incident(
        ticket_code="DN-202701-DUP1",
        title="Ngập úng tại chỗ cũ",
        description="Đã có người báo",
        status="TRIAGED",
        priority="HIGH",
        channel="WEB",
        address_text="Cầu Rồng, Hải Châu",
        duplicate_count=1,
    )
    monkeypatch.setattr("app.api.v1.endpoints.webhooks.send_facebook_message", mock_send)
    monkeypatch.setattr(
        "app.api.v1.endpoints.webhooks._find_nearby_open_incident",
        AsyncMock(return_value=existing),
    )

    messenger_session_manager.update_image("psid_dup", "https://cdn.fbsbx.com/v/dup.jpg")
    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_id_101",
                "messaging": [
                    {
                        "sender": {"id": "psid_dup"},
                        "recipient": {"id": "page_id_101"},
                        "message": {
                            "mid": "mid_dup",
                            "attachments": [
                                {"type": "location", "payload": {"coordinates": {"lat": 16.0611, "long": 108.2208}}}
                            ],
                        },
                    }
                ],
            }
        ],
    }
    res = await client.post("/api/v1/webhooks/facebook", json=payload)
    assert res.status_code == 200
    assert existing.duplicate_count == 2
    assert mock_db_session.committed is True
    assert len(mock_db_session.added) == 0
    assert "DN-202701-DUP1" in mock_send.await_args.args[1]
    assert mock_send.await_args.kwargs["buttons"][0]["payload"] == "TRACK:DN-202701-DUP1"

