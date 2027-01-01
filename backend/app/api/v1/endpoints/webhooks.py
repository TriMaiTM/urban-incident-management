"""Endpoints for Facebook Messenger Webhooks."""

from datetime import datetime, timedelta, timezone
import logging
import secrets
import string
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Response,
    status,
)
from geoalchemy2 import Geography
from geoalchemy2.functions import ST_Contains, ST_DWithin, ST_MakePoint, ST_SetSRID
from sqlalchemy import cast, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.endpoints.incidents import (
    _get_upload_dirs,
    calculate_sla_due_at,
    process_incident_ai_triage,
)
from app.core.config import settings
from app.core.database import get_db
from app.models.incident import Incident, IncidentHistory, IncidentMedia
from app.models.zone import SystemZone
from app.schemas.webhook import FacebookWebhookPayload
from app.services.anonymizer import anonymize_image
from app.services.messenger import (
    download_image_bytes,
    extract_coordinates_from_text,
    extract_ticket_code,
    forward_geocode_danang,
    looks_like_danang_address,
    messenger_session_manager,
    reverse_geocode_danang,
    send_facebook_message,
)
from app.services.trust_verifier import compute_image_sha256, extract_exif_metadata

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])

DANANG_OUT_OF_BOUNDS_MESSAGE = (
    "Tiếc quá, vị trí này nằm ngoài khu vực hỗ trợ của Đà Nẵng rồi ạ. "
    "Hiện bên mình chỉ tiếp nhận sự cố trong địa bàn TP. Đà Nẵng thôi nhé."
)

LOCATION_GUIDANCE_MESSAGE = (
    "Bạn gửi giúp mình 1 ảnh hiện trường và vị trí sự cố nhé.\n\n"
    "Cách gửi vị trí nhanh:\n"
    "1. Mở Google Maps hoặc Apple Maps, chọn điểm sự cố rồi bấm Chia sẻ sang Messenger;\n"
    "2. Hoặc dán thẳng tọa độ vào đây (ví dụ: 16.0611, 108.2208)."
)

WELCOME_MESSAGE = (
    "Chào bạn, Tổng đài sự cố đô thị Đà Nẵng nghe ạ! "
    "Bạn gửi giúp mình 1 ảnh hiện trường kèm vị trí (chia sẻ từ Maps hoặc dán tọa độ) "
    "để bên mình kiểm tra và chuyển đơn vị xử lý nhé."
)

STATUS_LABELS_VI: dict[str, str] = {
    "SUBMITTED": "Mới tiếp nhận",
    "TRIAGED": "Đã phân loại · Chờ điều động",
    "ASSIGNED": "Đã giao đơn vị xử lý",
    "IN_PROGRESS": "Đang khắc phục tại hiện trường",
    "RESOLVED": "Đã xử lý · Chờ IOC nghiệm thu",
    "CONFIRMED": "Đã hoàn tất & nghiệm thu",
    "CLOSED": "Đã đóng phiếu",
    "REJECTED": "Bị từ chối tiếp nhận",
    "REOPENED": "Đã mở lại để xử lý bổ sung",
}


async def _validate_danang_geofence(db: AsyncSession, lat: float, long: float) -> bool:
    """Kiểm tra xem tọa độ GPS (lat, long) có thuộc ranh giới Đà Nẵng (system_zones) hay không.

    Tuân thủ thứ tự PostGIS SRID 4326: ST_MakePoint(long, lat) - long trước, lat sau (Bài học 7).
    """
    point_geom = ST_SetSRID(ST_MakePoint(long, lat), 4326)
    zone_stmt = (
        select(SystemZone.id)
        .where(
            SystemZone.is_active.is_(True),
            ST_Contains(SystemZone.boundary, point_geom),
        )
        .limit(1)
    )
    zone_res = await db.execute(zone_stmt)
    return zone_res.scalar_one_or_none() is not None


async def _resolve_danang_district(db: AsyncSession, lat: float, long: float) -> str | None:
    """Lấy tên quận/huyện Đà Nẵng từ bảng system_zones theo tọa độ WGS84."""
    try:
        point_geom = ST_SetSRID(ST_MakePoint(long, lat), 4326)
        zone_stmt = (
            select(SystemZone.name)
            .where(
                SystemZone.is_active.is_(True),
                ST_Contains(SystemZone.boundary, point_geom),
            )
            .limit(1)
        )
        zone_res = await db.execute(zone_stmt)
        val = zone_res.scalar_one_or_none()
        return val.strip() if isinstance(val, str) and val.strip() else None
    except Exception as exc:
        logger.debug("Could not resolve district name for (%s, %s): %s", lat, long, exc)
        return None


async def _find_nearby_open_incident(
    db: AsyncSession, lat: float, long: float, radius_m: int = 50
) -> Incident | None:
    """Tìm sự cố đang mở trong bán kính radius_m (mặc định 50m) để chống tạo phiếu trùng."""
    try:
        point_geog = cast(ST_SetSRID(ST_MakePoint(long, lat), 4326), Geography)
        loc_geog = cast(Incident.location, Geography)
        stmt = (
            select(Incident)
            .where(
                Incident.status.not_in(["RESOLVED", "CONFIRMED", "CLOSED", "REJECTED"]),
                ST_DWithin(loc_geog, point_geog, radius_m),
            )
            .limit(1)
        )
        res = await db.execute(stmt)
        val = res.scalar_one_or_none()
        return val if isinstance(val, Incident) else None
    except Exception as exc:
        logger.debug("Could not check nearby open incident for (%s, %s): %s", lat, long, exc)
        return None


async def _send_ticket_status(db: AsyncSession, psid: str, ticket_code: str) -> None:
    """Tra cứu trạng thái thật của mã phiếu DN-YYYYMM-XXXX và gửi phản hồi cho công dân."""
    clean_code = ticket_code.strip().upper()
    stmt = (
        select(Incident)
        .options(
            selectinload(Incident.category),
            selectinload(Incident.assigned_department),
        )
        .where(Incident.ticket_code == clean_code)
        .limit(1)
    )
    res = await db.execute(stmt)
    incident = res.scalar_one_or_none()
    if incident is None:
        await send_facebook_message(
            psid,
            f"Bên mình chưa tìm thấy phiếu {clean_code} ạ. Bạn kiểm tra lại mã giúp mình nhé.",
            quick_replies=[
                ("Báo sự cố mới", "REPORT_NEW"),
                ("Tra cứu mã khác", "TRACK_TICKET"),
            ],
        )
        return

    status_vi = STATUS_LABELS_VI.get(incident.status, incident.status)
    dept_name = (
        incident.assigned_department.name
        if incident.assigned_department is not None
        else "Đang chờ phân công"
    )
    sla_text = ""
    if incident.sla_due_at is not None:
        vn_tz = timezone(timedelta(hours=7))
        sla_vn = (
            incident.sla_due_at.astimezone(vn_tz)
            if incident.sla_due_at.tzinfo is not None
            else incident.sla_due_at + timedelta(hours=7)
        )
        sla_text = f"\nDự kiến hoàn tất trước {sla_vn.strftime('%H:%M %d/%m/%Y')}."

    location_text = incident.address_text or (
        f"{incident.district}, Đà Nẵng" if incident.district else "Đà Nẵng"
    )
    msg = (
        f"Phiếu {incident.ticket_code} hiện đang ở trạng thái: {status_vi}.\n"
        f"Nội dung: {incident.title}\n"
        f"Địa điểm: {location_text}\n"
        f"Đơn vị phụ trách: {dept_name}"
        f"{sla_text}"
    )
    await send_facebook_message(
        psid,
        msg,
        quick_replies=[
            ("Cập nhật lại", f"TRACK:{incident.ticket_code}"),
            ("Báo sự cố mới", "REPORT_NEW"),
        ],
    )


async def _handle_action_payload(db: AsyncSession, psid: str, payload: str) -> None:
    """Xử lý postback từ Persistent Menu / Get Started / Button Template / Quick Reply."""
    action = payload.strip()
    if action in {"GET_STARTED", "REPORT_NEW"}:
        messenger_session_manager.clear_session(psid)
        await send_facebook_message(
            psid,
            WELCOME_MESSAGE,
            quick_replies=[
                ("Hướng dẫn vị trí", "GUIDE_LOCATION"),
                ("Tra cứu mã phiếu", "TRACK_TICKET"),
            ],
        )
        return

    if action == "GUIDE_LOCATION":
        await send_facebook_message(
            psid,
            LOCATION_GUIDANCE_MESSAGE,
            quick_replies=[
                ("Tra cứu mã phiếu", "TRACK_TICKET"),
                ("Hủy phiên", "CANCEL_SESSION"),
            ],
        )
        return

    if action == "TRACK_TICKET":
        await send_facebook_message(
            psid,
            "Bạn gửi giúp mình mã phiếu (ví dụ: DN-202701-XXXX) để bên mình kiểm tra tình trạng xử lý nhé.",
            quick_replies=[("Báo sự cố mới", "REPORT_NEW")],
        )
        return

    if action == "CANCEL_SESSION":
        messenger_session_manager.clear_session(psid)
        await send_facebook_message(
            psid,
            "Mình đã hủy phiên đang gửi rồi ạ. Lúc nào cần báo sự cố mới, bạn cứ nhắn hoặc bấm bên dưới nhé.",
            quick_replies=[
                ("Báo sự cố mới", "REPORT_NEW"),
                ("Tra cứu mã phiếu", "TRACK_TICKET"),
            ],
        )
        return

    if action.startswith("TRACK:"):
        code = action.split(":", 1)[1].strip()
        if code:
            await _send_ticket_status(db, psid, code)
        return


@router.get("/facebook", response_class=Response)
async def verify_facebook_webhook(
    hub_mode: str | None = Query(None, alias="hub.mode"),
    hub_verify_token: str | None = Query(None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(None, alias="hub.challenge"),
) -> Response:
    """Xác minh Webhook từ Meta Developer Platform."""
    if (
        hub_mode != "subscribe"
        or not hub_verify_token
        or not settings.FACEBOOK_VERIFY_TOKEN
        or not secrets.compare_digest(hub_verify_token, settings.FACEBOOK_VERIFY_TOKEN)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Xác minh Webhook thất bại. Token không hợp lệ.",
        )

    return Response(
        content=str(hub_challenge or ""),
        media_type="text/plain",
        status_code=status.HTTP_200_OK,
    )


@router.post(
    "/facebook",
    status_code=status.HTTP_200_OK,
    summary="Tiếp nhận sự kiện từ Facebook Messenger Webhook",
)
async def handle_facebook_webhook(
    payload: FacebookWebhookPayload,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Xử lý sự kiện tin nhắn, postback, quick reply, ảnh, và tọa độ từ Facebook Messenger."""
    if payload.object != "page":
        return Response(content="NOT_A_PAGE", media_type="text/plain", status_code=200)

    # Tự động dọn dẹp các session bỏ dở quá hạn (TTL 15 phút)
    messenger_session_manager.cleanup_expired_sessions()

    for entry in payload.entry:
        for item in entry.messaging:
            psid = item.sender.id
            session = None

            # 0. Xử lý Postback (Get Started / Persistent Menu / Button Template)
            action_payload: str | None = None
            if item.postback and item.postback.payload:
                action_payload = item.postback.payload.strip()
            elif item.message and item.message.quick_reply and item.message.quick_reply.payload:
                action_payload = item.message.quick_reply.payload.strip()

            if action_payload is not None:
                if action_payload == "CONFIRM_LOC":
                    confirmed = messenger_session_manager.confirm_pending_location(psid)
                    if confirmed is None:
                        await send_facebook_message(
                            psid,
                            "Chưa có địa chỉ chờ xác nhận ạ. Bạn gửi giúp mình vị trí hoặc địa chỉ sự cố nhé.",
                            quick_replies=[
                                ("Hướng dẫn vị trí", "GUIDE_LOCATION"),
                                ("Hủy phiên", "CANCEL_SESSION"),
                            ],
                        )
                        continue
                    session = confirmed
                    if not session.image_url:
                        addr_label = session.pending_address or "Đà Nẵng"
                        session.pending_address = None
                        await send_facebook_message(
                            psid,
                            f"Đã nhận vị trí tại {addr_label}. Bạn gửi giúp 1 ảnh hiện trường để bên mình kiểm tra nhé.",
                            quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
                        )
                        continue
                elif action_payload == "RETRY_LOC":
                    messenger_session_manager.clear_pending_location(psid)
                    await send_facebook_message(
                        psid,
                        "Bạn nhắn lại địa chỉ rõ hơn (có tên đường, phường hoặc quận) hay chia sẻ vị trí từ Maps giúp mình nhé.",
                        quick_replies=[
                            ("Hướng dẫn vị trí", "GUIDE_LOCATION"),
                            ("Hủy phiên", "CANCEL_SESSION"),
                        ],
                    )
                    continue
                else:
                    await _handle_action_payload(db, psid, action_payload)
                    continue
            elif not item.message:
                continue
            else:
                # 0c. Nếu người dùng nhắn mã phiếu DN-YYYYMM-XXXX (không đính kèm ảnh), tra cứu ngay
                if item.message.text and not item.message.attachments:
                    queried_code = extract_ticket_code(item.message.text)
                    if queried_code and extract_coordinates_from_text(item.message.text) is None:
                        await _send_ticket_status(db, psid, queried_code)
                        continue

                session = messenger_session_manager.get_or_create_session(psid)

                # 1. Xử lý tin nhắn văn bản (quét tọa độ thông minh từ text)
                if item.message.text:
                    coords = extract_coordinates_from_text(item.message.text)
                    if coords is not None:
                        session = messenger_session_manager.update_text(psid, item.message.text.strip())
                        is_in_danang = await _validate_danang_geofence(db, coords[0], coords[1])
                        if not is_in_danang:
                            messenger_session_manager.clear_session(psid)
                            session = None
                            await send_facebook_message(
                                psid,
                                DANANG_OUT_OF_BOUNDS_MESSAGE,
                                quick_replies=[("Báo sự cố mới", "REPORT_NEW")],
                            )
                            continue

                        session = messenger_session_manager.update_location(psid, coords[0], coords[1])
                        has_image_att = bool(
                            item.message.attachments
                            and any(a.type == "image" for a in item.message.attachments)
                        )
                        if not session.image_url and not has_image_att:
                            district_name = await _resolve_danang_district(db, coords[0], coords[1])
                            addr = await reverse_geocode_danang(
                                coords[0], coords[1], fallback_district=district_name
                            )
                            await send_facebook_message(
                                psid,
                                f"Đã nhận vị trí tại {addr}. Bạn gửi giúp 1 ảnh hiện trường để bên mình kiểm tra nhé.",
                                quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
                            )
                    else:
                        clean_text = item.message.text.strip()
                        if (
                            not item.message.attachments
                            and not session.is_complete()
                            and session.lat is None
                            and looks_like_danang_address(clean_text)
                        ):
                            geo = await forward_geocode_danang(clean_text)
                            if geo is not None:
                                geo_lat, geo_lon, geo_addr = geo
                                if await _validate_danang_geofence(db, geo_lat, geo_lon):
                                    messenger_session_manager.set_pending_location(
                                        psid, geo_lat, geo_lon, geo_addr
                                    )
                                    await send_facebook_message(
                                        psid,
                                        f"Có phải vị trí sự cố ở {geo_addr} không ạ?",
                                        quick_replies=[
                                            ("Đúng rồi", "CONFIRM_LOC"),
                                            ("Nhập lại vị trí", "RETRY_LOC"),
                                        ],
                                    )
                                    continue

                        session = messenger_session_manager.update_text(psid, clean_text)
                        if not item.message.attachments and not session.is_complete():
                            if session.lat is None or session.long is None:
                                await send_facebook_message(
                                    psid,
                                    LOCATION_GUIDANCE_MESSAGE,
                                    quick_replies=[
                                        ("Tra cứu mã phiếu", "TRACK_TICKET"),
                                        ("Hủy phiên", "CANCEL_SESSION"),
                                    ],
                                )
                            else:
                                await send_facebook_message(
                                    psid,
                                    "Bên mình đã ghi nhận vị trí rồi ạ. Bạn gửi thêm 1 ảnh hiện trường để hoàn tất nhé.",
                                    quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
                                )

            # 2. Xử lý tệp đính kèm (attachments: ảnh, location native, hoặc link chia sẻ bản đồ)
            if item.message and item.message.attachments and session is not None:
                image_prompt_sent = False
                for att in item.message.attachments:
                    if att.type == "location" and att.payload and att.payload.coordinates:
                        lat = att.payload.coordinates.lat
                        long = att.payload.coordinates.long

                        is_in_danang = await _validate_danang_geofence(db, lat, long)
                        if not is_in_danang:
                            messenger_session_manager.clear_session(psid)
                            session = None
                            await send_facebook_message(
                                psid,
                                DANANG_OUT_OF_BOUNDS_MESSAGE,
                                quick_replies=[("Báo sự cố mới", "REPORT_NEW")],
                            )
                            break

                        session = messenger_session_manager.update_location(psid, lat, long)
                        if not session.image_url:
                            district_name = await _resolve_danang_district(db, lat, long)
                            addr = await reverse_geocode_danang(
                                lat, long, fallback_district=district_name
                            )
                            await send_facebook_message(
                                psid,
                                f"Đã nhận vị trí tại {addr}. Bạn gửi giúp 1 ảnh hiện trường để bên mình kiểm tra nhé.",
                                quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
                            )
                    elif att.type == "image" and att.payload and att.payload.url:
                        session = messenger_session_manager.update_image(psid, att.payload.url)
                        if (session.lat is None or session.long is None) and not image_prompt_sent:
                            image_prompt_sent = True
                            await send_facebook_message(
                                psid,
                                LOCATION_GUIDANCE_MESSAGE,
                                quick_replies=[
                                    ("Tra cứu mã phiếu", "TRACK_TICKET"),
                                    ("Hủy phiên", "CANCEL_SESSION"),
                                ],
                            )
                    elif att.payload and att.payload.url:
                        att_coords = extract_coordinates_from_text(att.payload.url)
                        if att_coords is not None:
                            is_in_danang = await _validate_danang_geofence(
                                db, att_coords[0], att_coords[1]
                            )
                            if not is_in_danang:
                                messenger_session_manager.clear_session(psid)
                                session = None
                                await send_facebook_message(
                                    psid,
                                    DANANG_OUT_OF_BOUNDS_MESSAGE,
                                    quick_replies=[("Báo sự cố mới", "REPORT_NEW")],
                                )
                                break

                            session = messenger_session_manager.update_location(
                                psid, att_coords[0], att_coords[1]
                            )
                            if not session.image_url:
                                district_name = await _resolve_danang_district(
                                    db, att_coords[0], att_coords[1]
                                )
                                addr = await reverse_geocode_danang(
                                    att_coords[0], att_coords[1], fallback_district=district_name
                                )
                                await send_facebook_message(
                                    psid,
                                    f"Đã nhận vị trí tại {addr}. Bạn gửi giúp 1 ảnh hiện trường để bên mình kiểm tra nhé.",
                                    quick_replies=[("Hủy phiên", "CANCEL_SESSION")],
                                )

            # 3. Kiểm tra hoàn thành session (đủ ảnh và tọa độ GPS)
            if session and session.is_complete():
                try:
                    assert session.image_url is not None
                    assert session.lat is not None
                    assert session.long is not None

                    # Anti-spam layer 1: per-PSID sliding-window rate limit (3 tickets / 10 min)
                    if messenger_session_manager.is_rate_limited(psid):
                        messenger_session_manager.clear_session(psid)
                        await send_facebook_message(
                            psid,
                            "Bạn vừa gửi khá nhiều phản ánh trong thời gian ngắn. Vui lòng đợi vài phút rồi gửi lại giúp mình nhé.",
                        )
                        continue

                    # Anti-spam layer 2: 50m spatial deduplication for open incidents
                    nearby = await _find_nearby_open_incident(
                        db, session.lat, session.long, radius_m=50
                    )
                    if nearby is not None:
                        nearby.duplicate_count = int(nearby.duplicate_count or 0) + 1
                        await db.commit()
                        messenger_session_manager.clear_session(psid)
                        await send_facebook_message(
                            psid,
                            (
                                f"Vị trí này đã có phản ánh đang được xử lý rồi ạ ({nearby.ticket_code}). "
                                f"Bên mình đã ghi nhận thêm lượt báo của bạn để ưu tiên kiểm tra sớm hơn nhé."
                            ),
                            buttons=[
                                {
                                    "type": "postback",
                                    "title": "Xem tiến độ phiếu",
                                    "payload": f"TRACK:{nearby.ticket_code}",
                                },
                                {
                                    "type": "postback",
                                    "title": "Báo sự cố mới",
                                    "payload": "REPORT_NEW",
                                },
                            ],
                        )
                        continue

                    image_bytes = await download_image_bytes(session.image_url)
                    private_dir, public_dir = _get_upload_dirs()

                    incident_id = uuid4()
                    orig_filename = f"{incident_id.hex}_orig_messenger.jpg"
                    anon_filename = f"{incident_id.hex}_anon_messenger.jpg"

                    orig_path = private_dir / orig_filename
                    anon_path = public_dir / anon_filename

                    with open(orig_path, "wb") as f:
                        f.write(image_bytes)

                    anonymize_image(orig_path, anon_path)

                    now = datetime.now(timezone.utc)
                    month_str = now.strftime("%Y%m")

                    # Anti-spam layer 3: real image SHA-256 + EXIF metadata for IOC trust scoring
                    image_sha256 = compute_image_sha256(image_bytes)
                    exif_meta = extract_exif_metadata(
                        image_bytes,
                        reported_lat=session.lat,
                        reported_lon=session.long,
                        now=now,
                    )
                    duplicate_image_ticket: str | None = None
                    try:
                        dup_img_stmt = (
                            select(Incident.ticket_code)
                            .where(Incident.ai_classification_raw["image_sha256"].astext == image_sha256)
                            .limit(1)
                        )
                        dup_val = (await db.execute(dup_img_stmt)).scalar_one_or_none()
                        if isinstance(dup_val, str) and dup_val:
                            duplicate_image_ticket = dup_val
                    except Exception:
                        duplicate_image_ticket = None

                    # Sinh mã phiếu DN-YYYYMM-XXXX với collision guard (Bài học 13)
                    service_request_id = f"DN-{month_str}-{''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(4))}"
                    for _ in range(5):
                        exists_stmt = (
                            select(Incident.id)
                            .where(Incident.ticket_code == service_request_id)
                            .limit(1)
                        )
                        if (await db.execute(exists_stmt)).scalar_one_or_none() is None:
                            break
                        service_request_id = f"DN-{month_str}-{''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(4))}"

                    district_name = await _resolve_danang_district(db, session.lat, session.long)
                    address_text = session.pending_address or await reverse_geocode_danang(
                        session.lat, session.long, fallback_district=district_name
                    )

                    incident = Incident(
                        id=incident_id,
                        ticket_code=service_request_id,
                        title="Phản ánh qua Facebook Messenger",
                        description=session.text or "Phản ánh hiện trường sự cố đô thị qua kênh Facebook Messenger",
                        priority="NORMAL",
                        status="SUBMITTED",
                        channel="MESSENGER",
                        citizen_contact=f"FB_PSID:{psid}",
                        address_text=address_text,
                        district=district_name,
                        location=ST_SetSRID(ST_MakePoint(session.long, session.lat), 4326),
                        duplicate_count=0,
                        ai_classification_raw={
                            "image_sha256": image_sha256,
                            "exif_meta": exif_meta,
                            "duplicate_image_ticket": duplicate_image_ticket,
                        },
                        sla_due_at=calculate_sla_due_at("NORMAL", now),
                        created_at=now,
                    )

                    orig_media = IncidentMedia(
                        incident_id=incident_id,
                        media_type="BEFORE_ORIGINAL",
                        file_url=str(private_dir / orig_filename),
                    )
                    anon_media = IncidentMedia(
                        incident_id=incident_id,
                        media_type="BEFORE_ANONYMIZED",
                        file_url=f"/uploads/public/{anon_filename}",
                    )
                    history = IncidentHistory(
                        incident_id=incident_id,
                        from_status=None,
                        to_status="SUBMITTED",
                        note="Tiếp nhận phản ánh từ Facebook Messenger Webhook",
                    )

                    db.add_all([incident, orig_media, anon_media, history])
                    await db.commit()
                    messenger_session_manager.record_ticket_submission(psid)

                    background_tasks.add_task(
                        process_incident_ai_triage,
                        incident_id=incident_id,
                        image_path=str(public_dir / anon_filename),
                        description=incident.description,
                    )

                    await send_facebook_message(
                        psid,
                        (
                            f"Cảm ơn bạn đã báo tin! Bên mình đã tiếp nhận và chuyển đơn vị phụ trách kiểm tra.\n"
                            f"Mã tra cứu: {service_request_id}\n"
                            f"Địa điểm: {address_text}\n"
                            f"Thông tin cá nhân trong ảnh đã được làm mờ để bảo vệ quyền riêng tư."
                        ),
                        buttons=[
                            {
                                "type": "postback",
                                "title": "Xem tiến độ phiếu",
                                "payload": f"TRACK:{service_request_id}",
                            },
                            {
                                "type": "postback",
                                "title": "Báo sự cố mới",
                                "payload": "REPORT_NEW",
                            },
                        ],
                    )
                    messenger_session_manager.clear_session(psid)
                except Exception as exc:
                    logger.exception(
                        "Lỗi khi xử lý phản ánh sự cố hoàn tất từ PSID %s: %s",
                        psid,
                        exc,
                    )
                    await db.rollback()
                    await send_facebook_message(
                        psid,
                        "Ôi, bên mình chưa tải được ảnh vừa gửi. Bạn thử gửi lại giúp mình 1 tấm khác nhé.",
                        quick_replies=[
                            ("Báo sự cố mới", "REPORT_NEW"),
                            ("Hủy phiên", "CANCEL_SESSION"),
                        ],
                    )

    return Response(content="EVENT_RECEIVED", media_type="text/plain", status_code=200)
