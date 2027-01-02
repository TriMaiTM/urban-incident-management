"""Incident ingestion, spatial deduplication, and management endpoints for Da Nang."""

from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import secrets
import shutil
import string
import tempfile
import time
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from geoalchemy2 import Geography
from geoalchemy2.functions import (
    ST_Contains,
    ST_Distance,
    ST_DWithin,
    ST_MakePoint,
    ST_SetSRID,
)
from sqlalchemy import cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_current_user_optional, require_roles
from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_db
from app.models.category import Category
from app.models.department import Department
from app.models.incident import Incident, IncidentFeedback, IncidentHistory, IncidentMedia
from app.models.user import User
from app.models.zone import SystemZone
from app.schemas.incident import (
    IncidentAnalyticsSummaryOut,
    IncidentAnalyzeImageOut,
    IncidentAssignIn,
    IncidentDetailOut,
    IncidentFeedbackCreateIn,
    IncidentFeedbackOut,
    IncidentListOut,
    IncidentMapFeature,
    IncidentMapFeatureCollectionOut,
    IncidentMapGeometry,
    IncidentMapProperties,
    IncidentMergeDuplicateIn,
    IncidentMergeDuplicateOut,
    IncidentNearbyItem,
    IncidentNearbyOut,
    IncidentNoteCreateIn,
    IncidentOut,
    IncidentTriageIn,
    IncidentTrustOut,
    IncidentVoteDuplicateOut,
    _extract_lat_lon,
    abbreviate_person_name,
)
from app.services.ai_classifier import classify_incident_image
from app.services.anonymizer import anonymize_image, blur_normalized_boxes
from app.services.trust_verifier import (
    _haversine_meters,
    compute_image_sha256,
    evaluate_incident_trust,
    extract_exif_metadata,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/incidents", tags=["Incidents & Field Reports"])

SLA_HOURS_BY_PRIORITY: dict[str, int] = {
    "EMERGENCY": 4,
    "HIGH": 12,
    "NORMAL": 24,
    "LOW": 48,
}

# In-memory sliding-window rate limit buckets for pre-submit AI image analysis.
# Note: Stored in process memory; applies to a single worker process only.
_ANALYZE_IMAGE_BUCKETS: dict[str, list[float]] = {}


def _resolve_analyze_image_rate_key(request: Request, current_user: User | None) -> str:
    """Resolve rate-limit key for analyze-image.

    - Authenticated users are keyed by `user:{current_user.id}`.
    - Anonymous guests are keyed by `ip:{client_ip}`. `X-Forwarded-For` is trusted
      ONLY when the direct connection peer (`request.client.host`) belongs to
      `settings.trusted_proxies_set` (`TRUSTED_PROXIES`); otherwise `request.client.host` is used.
    - Note: Rate-limit counters live in process memory and apply to a single worker process only.
    """
    if current_user is not None and getattr(current_user, "id", None) is not None:
        return f"user:{current_user.id}"

    direct_host = request.client.host if request.client and request.client.host else "unknown"
    trusted_proxies = settings.trusted_proxies_set
    if direct_host in trusted_proxies:
        xff = request.headers.get("x-forwarded-for", "")
        if xff and xff.strip():
            forwarded_ip = xff.split(",")[0].strip()
            if forwarded_ip:
                return f"ip:{forwarded_ip}"

    return f"ip:{direct_host}"


def _enforce_analyze_image_rate_limit(request: Request, current_user: User | None) -> None:
    """Enforce per-minute sliding-window rate limit for pre-submit AI image analysis.

    Note: Rate-limit state is stored in process memory (`_ANALYZE_IMAGE_BUCKETS`) and
    is accurate for a single worker process only.
    """
    limit = max(1, int(settings.ANALYZE_IMAGE_RATE_LIMIT_PER_MINUTE))
    now_mono = time.monotonic()
    window_start = now_mono - 60.0
    key = _resolve_analyze_image_rate_key(request, current_user)

    history = [ts for ts in _ANALYZE_IMAGE_BUCKETS.get(key, []) if ts > window_start]
    if len(history) >= limit:
        _ANALYZE_IMAGE_BUCKETS[key] = history
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Vượt quá giới hạn tần suất phân tích ảnh AI ({limit} lần/phút). Vui lòng thử lại sau.",
        )

    history.append(now_mono)
    _ANALYZE_IMAGE_BUCKETS[key] = history


def calculate_sla_due_at(
    priority: str | None,
    base_time: datetime | None = None,
    category_sla_hours: int | None = None,
) -> datetime:
    """Compute SLA deadline from base_time using priority and optional Category.default_sla_hours."""
    anchor = base_time if base_time is not None else datetime.now(timezone.utc)
    if anchor.tzinfo is None:
        anchor = anchor.replace(tzinfo=timezone.utc)
    prio = (priority or "NORMAL").upper()
    if isinstance(category_sla_hours, int) and category_sla_hours > 0:
        if prio == "EMERGENCY":
            hours = min(4, category_sla_hours)
        elif prio == "HIGH":
            hours = min(12, category_sla_hours)
        elif prio == "LOW":
            hours = max(48, category_sla_hours)
        else:
            hours = category_sla_hours
    else:
        hours = SLA_HOURS_BY_PRIORITY.get(prio, 24)
    return anchor + timedelta(hours=hours)


def generate_ticket_code() -> str:
    """Generate unique public ticket code formatted as DN-YYYYMM-XXXX."""
    now = datetime.now(timezone.utc)
    month_str = now.strftime("%Y%m")
    rand_chars = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(4))
    return f"DN-{month_str}-{rand_chars}"


def mask_citizen_contact(contact: str | None) -> str | None:
    """Mask citizen phone number / contact info according to Decree 13 privacy rules."""
    if not contact:
        return None
    s = contact.strip()
    if len(s) <= 4:
        return "***"
    if len(s) <= 7:
        return f"{s[:2]}***{s[-1:]}"
    prefix_len = 4 if len(s) >= 10 else 3
    suffix_len = 3
    return f"{s[:prefix_len]}***{s[-suffix_len:]}"


def _can_view_rejection_reason(incident_citizen_id: UUID | None, current_user: User | None) -> bool:
    """Return True only if current_user is the ticket owner, DISPATCHER, or ADMIN."""
    if current_user is None:
        return False
    if current_user.role in {"ADMIN", "DISPATCHER"}:
        return True
    if incident_citizen_id is not None and incident_citizen_id == current_user.id:
        return True
    return False


def _apply_incident_out_privacy(
    item: IncidentOut,
    incident_citizen_id: UUID | None,
    current_user: User | None,
) -> IncidentOut:
    """Enforce rejection_reason and citizen_id visibility on summary IncidentOut."""
    if not _can_view_rejection_reason(incident_citizen_id, current_user):
        item.rejection_reason = None
        item.citizen_id = None
    return item


_SENSITIVE_AI_RAW_KEYS = {
    "exif_meta",
    "image_sha256",
    "duplicate_image_ticket",
    "privacy_boxes",
    "authenticity_note",
    "after_proof_verification",
}


def _apply_incident_detail_privacy(
    detail_out: IncidentDetailOut,
    current_user: User | None,
    mask_contact_and_media: bool = True,
) -> IncidentDetailOut:
    """Enforce Decree 13 PII masking, sensitive AI/EXIF stripping, rejection_reason RBAC, and technician name abbreviation."""
    is_privileged = current_user is not None and current_user.role in {"ADMIN", "DISPATCHER"}
    is_owner = (
        current_user is not None
        and detail_out.citizen_id is not None
        and current_user.id == detail_out.citizen_id
    )
    if mask_contact_and_media and not is_privileged:
        if detail_out.citizen_contact and not is_owner:
            detail_out.citizen_contact = None
        elif detail_out.citizen_contact and is_owner:
            detail_out.citizen_contact = mask_citizen_contact(detail_out.citizen_contact)
        detail_out.media = [m for m in detail_out.media if m.media_type != "BEFORE_ORIGINAL"]
        if isinstance(detail_out.ai_classification_raw, dict):
            detail_out.ai_classification_raw = {
                k: v
                for k, v in detail_out.ai_classification_raw.items()
                if k not in _SENSITIVE_AI_RAW_KEYS
            }

    if not _can_view_rejection_reason(detail_out.citizen_id, current_user):
        detail_out.rejection_reason = None
        for h in detail_out.history:
            if h.to_status == "REJECTED":
                h.note = None

    if current_user is None and detail_out.assigned_technician_name:
        detail_out.assigned_technician_name = abbreviate_person_name(detail_out.assigned_technician_name)

    return detail_out


def _get_upload_dirs() -> tuple[Path, Path]:
    """Resolve and create private and public upload directories."""
    base_dir = Path(settings.UPLOAD_DIR)
    if not base_dir.is_absolute() and Path("backend").is_dir():
        base_dir = Path("backend") / base_dir

    private_dir = base_dir / "private"
    public_dir = base_dir / "public"
    private_dir.mkdir(parents=True, exist_ok=True)
    public_dir.mkdir(parents=True, exist_ok=True)
    return private_dir, public_dir


async def _resolve_incident(
    db: AsyncSession,
    id_or_code: str | UUID,
    load_relations: bool = True,
) -> Incident | None:
    """Resolve an Incident by either UUID primary key or public ticket_code (DN-YYYYMM-XXXX)."""
    clean_ref = str(id_or_code).strip()
    parsed_uuid: UUID | None = None
    if isinstance(id_or_code, UUID):
        parsed_uuid = id_or_code
    else:
        try:
            parsed_uuid = UUID(clean_ref)
        except (ValueError, TypeError):
            parsed_uuid = None

    if not load_relations:
        if parsed_uuid is not None:
            inc = await db.get(Incident, parsed_uuid)
            if inc is not None:
                return inc
            stmt = select(Incident).where(Incident.id == parsed_uuid)
            return (await db.execute(stmt)).scalar_one_or_none()
        stmt = select(Incident).where(Incident.ticket_code == clean_ref)
        return (await db.execute(stmt)).scalar_one_or_none()

    options = [
        selectinload(Incident.category),
        selectinload(Incident.assigned_department),
        selectinload(Incident.assigned_technician),
        selectinload(Incident.media),
        selectinload(Incident.history),
        selectinload(Incident.feedback),
    ]
    if parsed_uuid is not None:
        stmt = select(Incident).where(Incident.id == parsed_uuid).options(*options)
    else:
        stmt = select(Incident).where(Incident.ticket_code == clean_ref).options(*options)

    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def process_incident_ai_triage(
    incident_id: UUID,
    image_path: str,
    description: str,
    db_session: AsyncSession | None = None,
) -> None:
    """Background task to run Decree 13 blurring and DeepSeek Vision classification for auto-triage.

    Note: OpenCV Haar Cascade blurring is best-effort and does not catch every face or license plate.
    Temporary blurred files are always deleted in `finally`, and neither image data nor analysis
    content is written to application logs.
    """
    async def _execute_triage(session: AsyncSession) -> None:
        # 1. Fetch valid categories and departments
        cat_stmt = select(Category)
        cat_res = await session.execute(cat_stmt)
        categories = list(cat_res.scalars().all())
        category_map = {c.code: c for c in categories}
        allowed_cat_codes = list(category_map.keys())

        dept_stmt = select(Department)
        dept_res = await session.execute(dept_stmt)
        departments = list(dept_res.scalars().all())
        department_map = {d.code: d for d in departments}
        allowed_dept_codes = list(department_map.keys())

        # Pre-check status before invoking external Vision AI to avoid wasted quota on cancelled/triaged tickets
        pre_inc = (
            await session.execute(select(Incident).where(Incident.id == incident_id))
        ).scalar_one_or_none()
        if not pre_inc:
            logger.warning("Incident %s not found for AI background triage", incident_id)
            return
        if pre_inc.status != "SUBMITTED":
            logger.info(
                "Skipping AI background triage for incident %s (status already %s)",
                incident_id,
                pre_inc.status,
            )
            return

        # 2. Enforce Decree 13 blurring into a temporary file BEFORE calling Vision AI
        temp_dir = Path(tempfile.mkdtemp(prefix="ai_triage_"))
        temp_anon_path = temp_dir / f"{incident_id.hex}_triage_anon.jpg"
        try:
            classify_path = str(temp_anon_path)
            try:
                anonymize_image(image_path, temp_anon_path)
            except FileNotFoundError:
                classify_path = str(image_path)

            ai_res = await classify_incident_image(
                image_path=classify_path,
                description=description,
                allowed_category_codes=allowed_cat_codes if allowed_cat_codes else None,
                allowed_department_codes=allowed_dept_codes if allowed_dept_codes else None,
            )
        finally:
            temp_anon_path.unlink(missing_ok=True)
            shutil.rmtree(temp_dir, ignore_errors=True)

        # 3. Load incident and guard against race conditions (only auto-triage SUBMITTED tickets)
        inc_stmt = select(Incident).where(Incident.id == incident_id)
        inc_res = await session.execute(inc_stmt)
        incident = inc_res.scalar_one_or_none()
        if not incident:
            logger.warning("Incident %s not found for AI background triage", incident_id)
            return
        if incident.status != "SUBMITTED":
            logger.info(
                "Skipping AI background triage for incident %s (status already changed to %s)",
                incident_id,
                incident.status,
            )
            return

        # 4. Map category, department, priority suggestion, and SLA
        existing_raw = (
            dict(incident.ai_classification_raw)
            if isinstance(incident.ai_classification_raw, dict)
            else {}
        )
        citizen_prio = existing_raw.get("citizen_suggested_priority")
        citizen_cat_code = existing_raw.get("citizen_suggested_category_code")

        matched_cat = category_map.get(str(citizen_cat_code)) if citizen_cat_code else None
        if not matched_cat:
            matched_cat = category_map.get(ai_res["category_code"])
        matched_dept = department_map.get(ai_res["suggested_department_code"])

        if incident.category_id is None and matched_cat is not None:
            incident.category_id = matched_cat.id
        if isinstance(citizen_prio, str) and citizen_prio in SLA_HOURS_BY_PRIORITY and citizen_prio != "EMERGENCY":
            incident.priority = citizen_prio
        else:
            incident.priority = ai_res["priority"]
        if incident.assigned_department_id is None and matched_dept is not None:
            incident.assigned_department_id = matched_dept.id

        # Enrich generic Messenger titles/descriptions with AI Vision summary
        raw_summary = ai_res.get("summary_vi")
        if (
            incident.title == "Phản ánh qua Facebook Messenger"
            and isinstance(raw_summary, str)
            and raw_summary.strip()
        ):
            clean_summary = raw_summary.strip()
            cat_label_map = {
                "FLOODING": "Ngập úng",
                "ROAD_DAMAGE": "Hư hỏng đường",
                "FALLEN_TREE": "Cây đổ",
                "GARBAGE": "Rác thải",
                "STREETLIGHT": "Đèn đường",
                "OTHER": "Sự cố đô thị",
            }
            resolved_cat_code = (
                getattr(matched_cat, "code", None)
                or ai_res.get("category_code")
                or "OTHER"
            )
            cat_short = cat_label_map.get(str(resolved_cat_code), "Sự cố đô thị")
            if len(clean_summary) <= 90:
                summary_short = clean_summary
            else:
                sliced = clean_summary[:90]
                last_space = sliced.rfind(" ")
                summary_short = (
                    f"{(sliced[:last_space] if last_space > 54 else sliced).rstrip()}…"
                )
            incident.title = f"{cat_short}: {summary_short}"
            if (
                incident.description
                == "Phản ánh hiện trường sự cố đô thị qua kênh Facebook Messenger"
            ):
                incident.description = clean_summary

        merged_raw: dict[str, object] = dict(ai_res)
        extra_boxes = merged_raw.pop("privacy_boxes", None)
        if isinstance(extra_boxes, list) and extra_boxes:
            try:
                blur_normalized_boxes(image_path, image_path, extra_boxes)
            except Exception as blur_exc:
                logger.warning("Failed to blur AI privacy boxes on %s: %s", image_path, blur_exc)
        if citizen_prio is not None:
            merged_raw["citizen_suggested_priority"] = citizen_prio
        if citizen_cat_code is not None:
            merged_raw["citizen_suggested_category_code"] = citizen_cat_code
        for trust_key in ("image_sha256", "duplicate_image_ticket", "exif_meta"):
            if trust_key in existing_raw:
                merged_raw[trust_key] = existing_raw[trust_key]
        merged_raw["is_priority_suggested"] = (
            False if existing_raw.get("is_priority_suggested") is False else True
        )
        incident.ai_classification_raw = merged_raw
        incident.ai_confidence = ai_res["confidence"]
        cat_sla = getattr(matched_cat, "default_sla_hours", None) if matched_cat is not None else None
        incident.sla_due_at = calculate_sla_due_at(
            incident.priority,
            getattr(incident, "created_at", None) or datetime.now(timezone.utc),
            category_sla_hours=cat_sla if isinstance(cat_sla, int) else None,
        )

        old_status = incident.status
        incident.status = "TRIAGED"

        # 5. Record transition in IncidentHistory
        history = IncidentHistory(
            incident_id=incident.id,
            actor_id=None,
            from_status=old_status,
            to_status="TRIAGED",
            note=f"Hệ thống tự động phân loại bằng AI (Danh mục: {ai_res['category_code']}, Ưu tiên: {incident.priority})",
        )
        session.add(history)
        await session.commit()
        logger.info("Successfully triaged incident %s via AI background task", incident_id)

    if db_session is not None:
        await _execute_triage(db_session)
    else:
        async with AsyncSessionLocal() as session:
            try:
                await _execute_triage(session)
            except Exception as exc:
                logger.warning(
                    "AI triage background task failed for incident %s (%s)",
                    incident_id,
                    type(exc).__name__,
                )
                await session.rollback()


@router.post(
    "/analyze-image",
    response_model=IncidentAnalyzeImageOut,
    status_code=status.HTTP_200_OK,
    summary="Phân tích ảnh hiện trường bằng AI trước khi gửi (làm mờ Nghị định 13, không lưu ảnh)",
)
async def analyze_incident_image(
    request: Request,
    image: UploadFile = File(..., description="Ảnh chụp hiện trường cần phân tích AI"),
    description: str = Form("", description="Mô tả sơ bộ hiện trường (tùy chọn)"),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
) -> IncidentAnalyzeImageOut:
    """
    Phân tích ảnh hiện trường trước khi người dân bấm gửi phản ánh:
    - Giới hạn tần suất (Rate Limit): cấu hình qua `ANALYZE_IMAGE_RATE_LIMIT_PER_MINUTE` (mặc định 10 lần/phút).
      Khóa theo `user_id` nếu đã đăng nhập; nếu là khách thì khóa theo IP (`X-Forwarded-For` chỉ được tin cậy
      khi nguồn kết nối thuộc `TRUSTED_PROXIES`, mặc định dùng `request.client.host`).
      Lưu ý: Hạn mức được lưu trong bộ nhớ tiến trình (in-memory), chỉ đúng cho một tiến trình đơn lẻ.
    - Làm mờ khuôn mặt và biển số xe theo Nghị định 13/2023/NĐ-CP bằng OpenCV Haar Cascade trong thư mục tạm
      TRƯỚC khi gửi ảnh sang DeepSeek Vision, và xóa ngay tệp tạm trong khối `finally` (không lưu ảnh lên đĩa/DB).
      Lưu ý: Thuật toán làm mờ tự động chỉ mang tính hỗ trợ (best-effort) và không bắt hết mọi trường hợp
      (góc nghiêng, che khuất, ánh sáng yếu).
    - Không ghi dữ liệu ảnh hoặc nội dung phân tích vào log. Khi DeepSeek lỗi hoặc timeout, trả mã 502 Bad Gateway
      với thông điệp ngắn rõ ràng để giao diện hiển thị trạng thái lỗi.
    """
    _enforce_analyze_image_rate_limit(request, current_user)

    image_content = await image.read()
    if not image_content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tệp hình ảnh rỗng. Vui lòng tải lên ảnh chụp hiện trường hợp lệ.",
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(image_content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Dung lượng tệp vượt quá giới hạn cho phép ({settings.MAX_UPLOAD_SIZE_MB}MB).",
        )

    raw_ext = Path(image.filename or "").suffix.lower()
    file_ext = raw_ext if raw_ext in [".jpg", ".jpeg", ".png", ".webp"] else ".jpg"

    temp_dir = Path(tempfile.mkdtemp(prefix="analyze_img_"))
    temp_orig = temp_dir / f"orig{file_ext}"
    temp_anon = temp_dir / "anon.jpg"

    try:
        normalized = False
        try:
            import io
            from PIL import Image

            with Image.open(io.BytesIO(image_content)) as pil_img:
                rgb_img = pil_img.convert("RGB")
                temp_orig = temp_dir / "orig.jpg"
                rgb_img.save(temp_orig, format="JPEG", quality=92)
                normalized = True
        except Exception:
            normalized = False

        if not normalized:
            with open(temp_orig, "wb") as f:
                f.write(image_content)

        try:
            anon_res = anonymize_image(temp_orig, temp_anon)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Không thể xử lý hình ảnh tải lên. Vui lòng chọn tệp ảnh JPG, PNG hoặc WebP hợp lệ.",
            )

        cat_res = await db.execute(select(Category))
        categories = [c for c in cat_res.scalars().all() if getattr(c, "code", None)]
        allowed_cat_codes = [c.code for c in categories] if categories else None

        dept_res = await db.execute(select(Department))
        departments = [d for d in dept_res.scalars().all() if getattr(d, "code", None)]
        allowed_dept_codes = [d.code for d in departments] if departments else None

        try:
            ai_res = await classify_incident_image(
                image_path=str(temp_anon),
                description=description or "",
                allowed_category_codes=allowed_cat_codes,
                allowed_department_codes=allowed_dept_codes,
                raise_on_error=True,
            )
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Dịch vụ phân tích ảnh AI tạm thời gián đoạn. Vui lòng tự chọn phân loại hoặc thử lại.",
            )

        if (
            ai_res.get("confidence") == 0.5
            and "hệ thống AI không phản hồi" in str(ai_res.get("summary_vi", ""))
        ):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Dịch vụ phân tích ảnh AI tạm thời gián đoạn. Vui lòng tự chọn phân loại hoặc thử lại.",
            )

        extra_faces = 0
        extra_plates = 0
        raw_privacy_boxes = ai_res.get("privacy_boxes")
        if isinstance(raw_privacy_boxes, list) and raw_privacy_boxes and temp_anon.is_file():
            extra_faces, extra_plates = blur_normalized_boxes(
                temp_anon, temp_anon, raw_privacy_boxes
            )

        anonymized_preview_base64: str | None = None
        if temp_anon.is_file():
            import base64
            import io

            raw_anon = temp_anon.read_bytes()
            if len(raw_anon) > 1_500_000:
                try:
                    from PIL import Image

                    with Image.open(io.BytesIO(raw_anon)) as im:
                        im = im.convert("RGB")
                        im.thumbnail((960, 960))
                        out_buf = io.BytesIO()
                        im.save(out_buf, format="JPEG", quality=80)
                        raw_anon = out_buf.getvalue()
                except Exception:
                    pass
            anonymized_preview_base64 = "data:image/jpeg;base64," + base64.b64encode(raw_anon).decode("ascii")
    finally:
        temp_orig.unlink(missing_ok=True)
        temp_anon.unlink(missing_ok=True)
        shutil.rmtree(temp_dir, ignore_errors=True)

    prio = str(ai_res.get("priority", "NORMAL")).upper()
    sla_hours = SLA_HOURS_BY_PRIORITY.get(prio, 24)
    total_faces = int(anon_res.get("faces_detected", 0)) + extra_faces
    total_plates = int(anon_res.get("plates_detected", 0)) + extra_plates

    return IncidentAnalyzeImageOut(
        category_code=str(ai_res["category_code"]),
        priority=prio,
        suggested_department_code=str(ai_res["suggested_department_code"]),
        summary_vi=str(ai_res["summary_vi"]),
        hazard_warning=str(ai_res["hazard_warning"]) if ai_res.get("hazard_warning") else None,
        confidence=float(ai_res["confidence"]),
        sla_hours=sla_hours,
        is_blurred=bool(anon_res.get("is_blurred", False)) or (extra_faces + extra_plates > 0),
        faces_detected=total_faces,
        plates_detected=total_plates,
        anonymized_preview_base64=anonymized_preview_base64,
    )


@router.post(
    "",
    response_model=IncidentDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Tiếp nhận phản ánh sự cố hiện trường từ người dân",
)
@router.post(
    "/",
    response_model=IncidentDetailOut,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
async def create_incident(
    background_tasks: BackgroundTasks,
    title: str = Form(..., min_length=3, max_length=255, description="Tiêu đề phản ánh sự cố"),
    description: str = Form(..., min_length=5, description="Mô tả chi tiết nội dung sự cố"),
    latitude: float = Form(..., ge=-90.0, le=90.0, description="Vĩ độ WGS84"),
    longitude: float = Form(..., ge=-180.0, le=180.0, description="Kinh độ WGS84"),
    address_text: str = Form(..., min_length=3, max_length=500, description="Địa chỉ hiện trường"),
    district: str | None = Form(None, max_length=100, description="Quận/Huyện"),
    ward: str | None = Form(None, max_length=100, description="Phường/Xã"),
    citizen_contact: str | None = Form(None, max_length=255, description="Số điện thoại hoặc phương thức liên hệ"),
    category_code: str | None = Form(None, max_length=50, description="Mã danh mục sự cố do người dân xác nhận"),
    priority: str | None = Form(None, max_length=50, description="Mức độ ưu tiên đề xuất: LOW, NORMAL, HIGH, EMERGENCY"),
    image: UploadFile = File(..., description="Ảnh chụp hiện trường sự cố"),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
) -> IncidentDetailOut:
    """
    Tiếp nhận phản ánh sự cố từ người dân:
    - Thẩm định hàng rào địa lý Đà Nẵng (PostGIS ST_Contains).
    - Lưu ảnh gốc bảo mật và tự động làm mờ khuôn mặt/biển số xe theo Nghị định 13/2023/NĐ-CP.
    - Sinh mã phiếu tra cứu công khai (DN-YYYYMM-XXXX).
    - Lưu sự cố và kích hoạt tác vụ AI DeepSeek Vision ngầm trong BackgroundTasks.
    """
    # 1. Hàng rào địa lý PostGIS theo từng Quận/Huyện đang hoạt động: Point(longitude, latitude)
    point_geom = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)
    zone_stmt = (
        select(SystemZone.name)
        .where(SystemZone.is_active.is_(True), ST_Contains(SystemZone.boundary, point_geom))
        .limit(1)
    )
    zone_result = await db.execute(zone_stmt)
    matched_zone_name = zone_result.scalar_one_or_none()
    if matched_zone_name is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Vị trí bạn chọn nằm ngoài phạm vi Vùng Đô thị Trung tâm Đà Nẵng (thử nghiệm đợt 1) hoặc khu vực đang tạm dừng tiếp nhận.",
        )
    if (not district or not district.strip()) and isinstance(matched_zone_name, str) and matched_zone_name != "DANANG_CORE":
        district = matched_zone_name

    # 2. Xử lý lưu trữ & Làm mờ ảnh bảo vệ quyền riêng tư
    image_content = await image.read()
    if not image_content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tệp hình ảnh rỗng. Vui lòng tải lên ảnh chụp hiện trường hợp lệ.",
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(image_content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Dung lượng tệp vượt quá giới hạn cho phép ({settings.MAX_UPLOAD_SIZE_MB}MB).",
        )

    raw_ext = Path(image.filename or "").suffix.lower()
    file_ext = raw_ext if raw_ext in [".jpg", ".jpeg", ".png", ".webp"] else ".jpg"

    unique_id = uuid4().hex
    orig_filename = f"{unique_id}_orig{file_ext}"
    anon_filename = f"{unique_id}_anon.jpg"

    private_dir, public_dir = _get_upload_dirs()
    orig_path = private_dir / orig_filename
    anon_path = public_dir / anon_filename

    with open(orig_path, "wb") as f:
        f.write(image_content)

    try:
        anonymize_image(orig_path, anon_path)
    except Exception as exc:
        orig_path.unlink(missing_ok=True)
        anon_path.unlink(missing_ok=True)
        logger.exception("Anonymization failed for image %s: %s", orig_path, exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể xử lý hình ảnh tải lên. Vui lòng kiểm tra định dạng ảnh hợp lệ.",
        )

    # 3. Kiểm tra priority và category_code đề xuất (không cho công dân tự ép EMERGENCY)
    chosen_priority = "NORMAL"
    clean_priority: str | None = None
    is_staff_submitter = current_user is not None and current_user.role in {"ADMIN", "DISPATCHER"}
    if priority and priority.strip():
        clean_priority = priority.strip().upper()
        if clean_priority not in SLA_HOURS_BY_PRIORITY:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Mức độ ưu tiên '{priority}' không hợp lệ. Phải thuộc {set(SLA_HOURS_BY_PRIORITY.keys())}.",
            )
        if clean_priority == "EMERGENCY" and not is_staff_submitter:
            # Citizens can suggest up to HIGH; EMERGENCY is assigned by AI Vision or IOC Dispatcher
            chosen_priority = "HIGH"
            clean_priority = "HIGH"
        else:
            chosen_priority = clean_priority

    clean_category_code: str | None = None
    matched_category: Category | None = None
    if category_code and category_code.strip():
        clean_category_code = category_code.strip().upper()
        cat_res = await db.execute(select(Category).where(Category.code == clean_category_code).limit(1))
        matched_category = cat_res.scalar_one_or_none()
        if matched_category is not None and getattr(matched_category, "is_active", True) is False:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Danh mục sự cố '{clean_category_code}' hiện đang tạm ngưng tiếp nhận.",
            )

    # 4. Sinh ticket_code độc nhất: DN-YYYYMM-XXXX
    ticket_code = generate_ticket_code()
    for _ in range(5):
        exists_stmt = select(Incident.id).where(Incident.ticket_code == ticket_code).limit(1)
        if (await db.execute(exists_stmt)).scalar_one_or_none() is None:
            break
        ticket_code = generate_ticket_code()

    # 5. Tạo bản ghi Incident (lưu priority như đề xuất, is_priority_suggested=True)
    #    Đồng thời ghi nhận mã băm ảnh & siêu dữ liệu EXIF phục vụ chấm điểm độ tin cậy IOC
    now = datetime.now(timezone.utc)
    image_sha256 = compute_image_sha256(image_content)
    exif_meta = extract_exif_metadata(
        image_content,
        reported_lat=latitude,
        reported_lon=longitude,
        now=now,
    )
    duplicate_image_ticket: str | None = None
    try:
        dup_img_stmt = (
            select(Incident.ticket_code)
            .where(Incident.ai_classification_raw["image_sha256"].astext == image_sha256)
            .order_by(Incident.created_at.desc())
            .limit(1)
        )
        dup_img_res = await db.execute(dup_img_stmt)
        matched_ticket = dup_img_res.scalar_one_or_none()
        if isinstance(matched_ticket, str) and matched_ticket:
            duplicate_image_ticket = matched_ticket
    except Exception:
        duplicate_image_ticket = None

    initial_ai_raw: dict[str, object] = {
        "is_priority_suggested": True,
        "image_sha256": image_sha256,
        "exif_meta": dict(exif_meta),
    }
    if duplicate_image_ticket:
        initial_ai_raw["duplicate_image_ticket"] = duplicate_image_ticket
    if clean_priority is not None:
        initial_ai_raw["citizen_suggested_priority"] = clean_priority
    if clean_category_code is not None:
        initial_ai_raw["citizen_suggested_category_code"] = clean_category_code

    incident = Incident(
        ticket_code=ticket_code,
        title=title,
        description=description,
        category_id=matched_category.id if matched_category else None,
        priority=chosen_priority,
        status="SUBMITTED",
        channel="WEB",
        citizen_id=current_user.id if current_user else None,
        citizen_contact=citizen_contact,
        location=point_geom,
        address_text=address_text,
        district=district,
        ward=ward,
        ai_classification_raw=initial_ai_raw,
        duplicate_count=0,
        sla_due_at=calculate_sla_due_at(chosen_priority, now),
        created_at=now,
    )
    if matched_category is not None:
        incident.category = matched_category
    db.add(incident)
    await db.flush()

    # 6. Tạo bản ghi IncidentMedia
    media_orig = IncidentMedia(
        incident_id=incident.id,
        media_type="BEFORE_ORIGINAL",
        file_url=f"/uploads/private/{orig_filename}",
    )
    media_anon = IncidentMedia(
        incident_id=incident.id,
        media_type="BEFORE_ANONYMIZED",
        file_url=f"/uploads/public/{anon_filename}",
    )
    db.add(media_orig)
    db.add(media_anon)

    # 7. Tạo bản ghi IncidentHistory
    history = IncidentHistory(
        incident_id=incident.id,
        actor_id=current_user.id if current_user else None,
        from_status=None,
        to_status="SUBMITTED",
        note="Sự cố được tiếp nhận từ phản ánh của người dân",
    )
    db.add(history)

    await db.commit()

    # 8. Tải đầy đủ quan hệ để serialize IncidentDetailOut
    reload_stmt = (
        select(Incident)
        .where(Incident.id == incident.id)
        .options(
            selectinload(Incident.category),
            selectinload(Incident.assigned_department),
            selectinload(Incident.assigned_technician),
            selectinload(Incident.media),
            selectinload(Incident.history),
            selectinload(Incident.feedback),
        )
    )
    loaded_incident = (await db.execute(reload_stmt)).scalar_one()
    if matched_category is not None and getattr(loaded_incident, "category", None) is None:
        loaded_incident.category = matched_category
    elif clean_category_code is not None and getattr(loaded_incident, "category", None) is None:
        setattr(loaded_incident, "category_code", clean_category_code)
    setattr(loaded_incident, "latitude", latitude)
    setattr(loaded_incident, "longitude", longitude)

    # 9. Đưa tác vụ AI DeepSeek Vision vào BackgroundTasks (truyền ảnh đã làm mờ anon_path)
    background_tasks.add_task(
        process_incident_ai_triage,
        loaded_incident.id,
        str(anon_path),
        description,
    )

    detail_out = IncidentDetailOut.model_validate(loaded_incident)
    return _apply_incident_detail_privacy(detail_out, current_user, mask_contact_and_media=True)


@router.get(
    "/nearby",
    response_model=IncidentNearbyOut,
    summary="Tìm kiếm các sự cố lân cận để phát hiện và gộp trùng lặp",
)
async def get_nearby_incidents(
    latitude: float = Query(..., ge=-90.0, le=90.0, description="Vĩ độ WGS84 điểm phản ánh"),
    longitude: float = Query(..., ge=-180.0, le=180.0, description="Kinh độ WGS84 điểm phản ánh"),
    radius: float = Query(50.0, ge=0.0, le=10000.0, description="Bán kính quét theo mét (mặc định 50m)"),
    limit: int = Query(10, ge=1, le=50, description="Số lượng sự cố tối đa"),
    db: AsyncSession = Depends(get_db),
) -> IncidentNearbyOut:
    """
    Quét tìm các sự cố chưa đóng trong bán kính radius (mặc định 50m) bằng PostGIS ST_DWithin trên Geography.
    Loại trừ các trạng thái: RESOLVED, CONFIRMED, CLOSED, REJECTED.
    Sắp xếp theo khoảng cách tăng dần.
    """
    point_geom = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)
    point_geog = cast(point_geom, Geography)
    loc_geog = cast(Incident.location, Geography)
    dist_expr = ST_Distance(loc_geog, point_geog).label("distance_meters")

    excluded_statuses = ["RESOLVED", "CONFIRMED", "CLOSED", "REJECTED"]
    stmt = (
        select(Incident, dist_expr)
        .options(selectinload(Incident.media), selectinload(Incident.category))
        .where(
            Incident.status.not_in(excluded_statuses),
            ST_DWithin(loc_geog, point_geog, radius),
        )
        .order_by(dist_expr.asc())
        .limit(limit)
    )

    result = await db.execute(stmt)
    rows = result.all()

    items: list[IncidentNearbyItem] = []
    for row in rows:
        inc: Incident = row[0]
        dist = float(row[1])

        coords = _extract_lat_lon(inc.location)
        inc_lat = coords[0] if coords else getattr(inc, "latitude", latitude)
        inc_lon = coords[1] if coords else getattr(inc, "longitude", longitude)

        # Only use public media types (BEFORE_ANONYMIZED or AFTER_PROOF), never leak BEFORE_ORIGINAL
        image_url: str | None = None
        if inc.media:
            for m in inc.media:
                if m.media_type in ["BEFORE_ANONYMIZED", "AFTER_PROOF"]:
                    image_url = m.file_url
                    break

        cat_code = (
            inc.category.code
            if getattr(inc, "category", None) is not None
            else getattr(inc, "category_code", None)
        )

        items.append(
            IncidentNearbyItem(
                id=inc.id,
                ticket_code=inc.ticket_code,
                title=inc.title,
                status=inc.status,
                priority=inc.priority,
                category_code=cat_code,
                distance_meters=round(dist, 2),
                latitude=inc_lat,
                longitude=inc_lon,
                created_at=inc.created_at,
                image_url=image_url,
            )
        )

    return IncidentNearbyOut(count=len(items), items=items)


@router.post(
    "/{id_or_code}/vote-duplicate",
    response_model=IncidentVoteDuplicateOut,
    summary="Xác nhận sự cố trùng lặp và tăng bộ đếm trùng lặp",
)
async def vote_duplicate(
    id_or_code: str,
    db: AsyncSession = Depends(get_db),
) -> IncidentVoteDuplicateOut:
    """
    Người dân xác nhận sự cố gặp phải trùng với sự cố đã có tại hiện trường,
    hệ thống tăng duplicate_count thêm 1 đơn vị. Hỗ trợ truyền UUID hoặc ticket_code.
    """
    incident = await _resolve_incident(db, id_or_code, load_relations=False)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy sự cố với ID/mã phiếu '{id_or_code}'.",
        )
    if incident.status in {"CLOSED", "REJECTED", "CONFIRMED", "RESOLVED"} or getattr(incident, "is_duplicate_of_id", None) is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể xác nhận trùng lặp cho sự cố đã hoàn tất, đã từ chối hoặc đã được gộp.",
        )

    incident.duplicate_count += 1
    await db.commit()
    await db.refresh(incident)

    return IncidentVoteDuplicateOut(
        incident_id=incident.id,
        ticket_code=incident.ticket_code,
        duplicate_count=incident.duplicate_count,
        message="Ghi nhận phản ánh trùng lặp thành công. Cảm ơn đóng góp của bạn.",
    )


@router.post(
    "/{id_or_code}/merge-duplicate",
    response_model=IncidentMergeDuplicateOut,
    summary="Gộp một phiếu sự cố trùng lặp vào phiếu chính (ADMIN, DISPATCHER)",
)
async def merge_duplicate_incident(
    id_or_code: str,
    payload: IncidentMergeDuplicateIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DISPATCHER"])),
) -> IncidentMergeDuplicateOut:
    """
    Điều phối viên IOC gộp một phiếu trùng lặp (duplicate_incident_id_or_code) vào phiếu gốc (id_or_code):
    - Tăng `duplicate_count` của phiếu gốc thêm 1.
    - Gán `is_duplicate_of_id = primary.id` và chuyển trạng thái phiếu trùng sang `REJECTED` kèm lịch sử.
    """
    primary = await _resolve_incident(db, id_or_code, load_relations=True)
    if not primary:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy phiếu chính với ID/mã '{id_or_code}'.",
        )

    dup = await _resolve_incident(db, payload.duplicate_incident_id_or_code, load_relations=True)
    if not dup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy phiếu trùng lặp với ID/mã '{payload.duplicate_incident_id_or_code}'.",
        )

    if primary.id == dup.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể gộp một phiếu sự cố với chính nó.",
        )

    if dup.status not in {"SUBMITTED", "TRIAGED", "ASSIGNED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Chỉ có thể gộp phiếu đang ở trạng thái 'SUBMITTED', 'TRIAGED' hoặc 'ASSIGNED' (trạng thái hiện tại: '{dup.status}').",
        )

    now = datetime.now(timezone.utc)
    old_dup_status = dup.status
    dup.is_duplicate_of_id = primary.id
    dup.status = "REJECTED"
    primary.duplicate_count += 1

    merge_note = (
        payload.note.strip()
        if payload.note and payload.note.strip()
        else f"Đã gộp trùng lặp vào phiếu chính {primary.ticket_code}"
    )
    history = IncidentHistory(
        incident_id=dup.id,
        actor_id=current_user.id,
        from_status=old_dup_status,
        to_status="REJECTED",
        note=merge_note,
        created_at=now,
    )
    db.add(history)
    db.add(dup)
    db.add(primary)
    await db.commit()

    return IncidentMergeDuplicateOut(
        primary_incident_id=primary.id,
        primary_ticket_code=primary.ticket_code,
        duplicate_incident_id=dup.id,
        duplicate_ticket_code=dup.ticket_code,
        duplicate_count=primary.duplicate_count,
        message=f"Đã gộp phiếu {dup.ticket_code} vào phiếu chính {primary.ticket_code}.",
    )


@router.patch(
    "/{id_or_code}/triage",
    response_model=IncidentDetailOut,
    summary="Duyệt phân loại sự cố và ấn định hạn xử lý SLA",
)
async def triage_incident(
    id_or_code: str,
    payload: IncidentTriageIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DISPATCHER"])),
) -> IncidentDetailOut:
    """
    Điều phối viên (IOC Dispatcher) duyệt phân loại sự cố:
    - Kiểm tra quyền truy cập (ADMIN hoặc DISPATCHER).
    - Tải sự cố theo UUID hoặc ticket_code với đầy đủ quan hệ selectinload.
    - Kiểm tra danh mục (Category) và phòng ban/đơn vị (Department) hợp lệ.
    - Thẩm định mức độ ưu tiên (LOW, NORMAL, HIGH, EMERGENCY).
    - Tính hạn SLA: lấy default_sla_hours từ Category (nếu EMERGENCY: giảm 50%, tối thiểu 1 giờ).
    - Chuyển trạng thái sang TRIAGED và cập nhật category_id, priority, assigned_department_id.
    - Ghi lịch sử biến động trạng thái vào IncidentHistory.
    """
    incident = await _resolve_incident(db, id_or_code, load_relations=True)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy sự cố với ID/mã phiếu '{id_or_code}'.",
        )

    if incident.status in {"CLOSED", "REJECTED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Không thể điều phối sự cố đã kết thúc (trạng thái hiện tại: '{incident.status}').",
        )
    if incident.status not in {"SUBMITTED", "TRIAGED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Chỉ có thể điều phối phân loại khi sự cố đang ở trạng thái 'SUBMITTED' hoặc 'TRIAGED' (trạng thái hiện tại: '{incident.status}').",
        )

    category = await db.get(Category, payload.category_id)
    if not category:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy danh mục sự cố với ID '{payload.category_id}'.",
        )
    if getattr(category, "is_active", True) is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Danh mục sự cố '{category.name}' hiện đang tạm ngưng.",
        )

    department = await db.get(Department, payload.assigned_department_id)
    if not department:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy phòng ban/đơn vị với ID '{payload.assigned_department_id}'.",
        )

    allowed_priorities = {"LOW", "NORMAL", "HIGH", "EMERGENCY"}
    if payload.priority not in allowed_priorities:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Mức độ ưu tiên '{payload.priority}' không hợp lệ. Phải thuộc {allowed_priorities}.",
        )

    now = datetime.now(timezone.utc)
    base_created = getattr(incident, "created_at", None) or now
    cat_sla = getattr(category, "default_sla_hours", None)
    incident.sla_due_at = calculate_sla_due_at(
        payload.priority,
        base_created,
        category_sla_hours=cat_sla if isinstance(cat_sla, int) else None,
    )

    old_status = incident.status
    incident.category_id = payload.category_id
    incident.category = category
    incident.priority = payload.priority
    incident.assigned_department_id = payload.assigned_department_id
    incident.assigned_department = department
    incident.status = "TRIAGED"
    triage_raw = dict(incident.ai_classification_raw) if isinstance(incident.ai_classification_raw, dict) else {}
    triage_raw["is_priority_suggested"] = False
    incident.ai_classification_raw = triage_raw

    history_note = (
        payload.note
        if payload.note
        else f"Điều phối viên duyệt phân loại sự cố: Danh mục {category.name}, mức ưu tiên {incident.priority}, giao đơn vị {department.name}"
    )
    history = IncidentHistory(
        incident_id=incident.id,
        actor_id=current_user.id,
        from_status=old_status,
        to_status="TRIAGED",
        note=history_note,
        created_at=now,
    )
    db.add(history)
    db.add(incident)
    await db.commit()

    reload_stmt = (
        select(Incident)
        .where(Incident.id == incident.id)
        .options(
            selectinload(Incident.category),
            selectinload(Incident.assigned_department),
            selectinload(Incident.assigned_technician),
            selectinload(Incident.media),
            selectinload(Incident.history),
            selectinload(Incident.feedback),
        )
    )
    loaded_res = await db.execute(reload_stmt)
    loaded_incident = loaded_res.scalar_one_or_none()
    if not loaded_incident:
        loaded_incident = incident
    else:
        if loaded_incident.category is None:
            loaded_incident.category = category
        if loaded_incident.assigned_department is None:
            loaded_incident.assigned_department = department

    coords = _extract_lat_lon(loaded_incident.location)
    if coords:
        setattr(loaded_incident, "latitude", coords[0])
        setattr(loaded_incident, "longitude", coords[1])
    elif hasattr(incident, "latitude") and hasattr(incident, "longitude"):
        setattr(loaded_incident, "latitude", getattr(incident, "latitude"))
        setattr(loaded_incident, "longitude", getattr(incident, "longitude"))

    if loaded_incident.history is not None and history not in loaded_incident.history:
        loaded_incident.history.append(history)

    detail_out = IncidentDetailOut.model_validate(loaded_incident)
    return _apply_incident_detail_privacy(detail_out, current_user, mask_contact_and_media=True)


@router.patch(
    "/{id_or_code}/assign",
    response_model=IncidentDetailOut,
    summary="Phân công đơn vị hoặc cán bộ kỹ thuật xử lý sự cố hiện trường",
)
async def assign_incident(
    id_or_code: str,
    payload: IncidentAssignIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DISPATCHER"])),
) -> IncidentDetailOut:
    """
    Phân công sự cố cho đơn vị hoặc kỹ thuật viên hiện trường:
    - Kiểm tra quyền truy cập (ADMIN hoặc DISPATCHER).
    - Tải sự cố theo UUID hoặc ticket_code với đầy đủ quan hệ selectinload.
    - Nếu gán assigned_department_id: kiểm tra Department tồn tại.
    - Nếu gán assigned_technician_id: kiểm tra User tồn tại và có vai trò TECHNICIAN, DISPATCHER hoặc ADMIN.
    - Chuyển trạng thái sự cố sang ASSIGNED.
    - Ghi lịch sử biến động trạng thái vào IncidentHistory.
    """
    incident = await _resolve_incident(db, id_or_code, load_relations=True)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy sự cố với ID/mã phiếu '{id_or_code}'.",
        )

    if incident.status in {"CLOSED", "REJECTED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Không thể phân công sự cố đã kết thúc (trạng thái hiện tại: '{incident.status}').",
        )
    if incident.status not in {"TRIAGED", "ASSIGNED", "IN_PROGRESS", "REOPENED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Chỉ có thể phân công khi sự cố đang ở trạng thái 'TRIAGED', 'ASSIGNED', 'IN_PROGRESS' hoặc 'REOPENED' (trạng thái hiện tại: '{incident.status}').",
        )

    if payload.assigned_department_id is None and payload.assigned_technician_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vui lòng cung cấp ít nhất đơn vị xử lý hoặc cán bộ kỹ thuật phụ trách.",
        )

    assigned_dept: Department | None = None
    if payload.assigned_department_id is not None:
        assigned_dept = await db.get(Department, payload.assigned_department_id)
        if not assigned_dept:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Không tìm thấy phòng ban/đơn vị với ID '{payload.assigned_department_id}'.",
            )
        incident.assigned_department_id = payload.assigned_department_id
        incident.assigned_department = assigned_dept

    assigned_tech: User | None = None
    if payload.assigned_technician_id is not None:
        assigned_tech = await db.get(User, payload.assigned_technician_id)
        if not assigned_tech:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Không tìm thấy cán bộ kỹ thuật với ID '{payload.assigned_technician_id}'.",
            )
        if getattr(assigned_tech, "is_locked", False):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Không thể giao việc cho tài khoản kỹ thuật viên đang bị khóa.",
            )
        if assigned_tech.role != "TECHNICIAN":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Chỉ có thể giao việc trực tiếp cho tài khoản có vai trò 'TECHNICIAN' (hiện tại: '{assigned_tech.role}').",
            )
        if not bool(getattr(assigned_tech, "is_on_shift", False)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Kỹ thuật viên này đang nghỉ ca. Vui lòng chọn kỹ thuật viên đang trực hoặc giao về hàng đợi đơn vị.",
            )
        incident.assigned_technician_id = payload.assigned_technician_id
        incident.assigned_technician = assigned_tech

    old_status = incident.status
    incident.status = "ASSIGNED"
    assign_raw = dict(incident.ai_classification_raw) if isinstance(incident.ai_classification_raw, dict) else {}
    assign_raw["is_priority_suggested"] = False
    incident.ai_classification_raw = assign_raw

    now = datetime.now(timezone.utc)
    history_note = payload.note or "Phân công đơn vị/kỹ thuật viên phụ trách xử lý hiện trường"
    history = IncidentHistory(
        incident_id=incident.id,
        actor_id=current_user.id,
        from_status=old_status,
        to_status="ASSIGNED",
        note=history_note,
        created_at=now,
    )
    db.add(history)
    db.add(incident)
    await db.commit()

    reload_stmt = (
        select(Incident)
        .where(Incident.id == incident.id)
        .options(
            selectinload(Incident.category),
            selectinload(Incident.assigned_department),
            selectinload(Incident.assigned_technician),
            selectinload(Incident.media),
            selectinload(Incident.history),
            selectinload(Incident.feedback),
        )
    )
    loaded_res = await db.execute(reload_stmt)
    loaded_incident = loaded_res.scalar_one_or_none()
    if not loaded_incident:
        loaded_incident = incident
    else:
        if loaded_incident.category is None and incident.category is not None:
            loaded_incident.category = incident.category
        if loaded_incident.assigned_department is None and incident.assigned_department is not None:
            loaded_incident.assigned_department = incident.assigned_department
        if loaded_incident.assigned_technician is None and incident.assigned_technician is not None:
            loaded_incident.assigned_technician = incident.assigned_technician

    coords = _extract_lat_lon(loaded_incident.location)
    if coords:
        setattr(loaded_incident, "latitude", coords[0])
        setattr(loaded_incident, "longitude", coords[1])
    elif hasattr(incident, "latitude") and hasattr(incident, "longitude"):
        setattr(loaded_incident, "latitude", getattr(incident, "latitude"))
        setattr(loaded_incident, "longitude", getattr(incident, "longitude"))

    if loaded_incident.history is not None and history not in loaded_incident.history:
        loaded_incident.history.append(history)

    detail_out = IncidentDetailOut.model_validate(loaded_incident)
    return _apply_incident_detail_privacy(detail_out, current_user, mask_contact_and_media=True)


@router.patch(
    "/{id_or_code}/status",
    response_model=IncidentDetailOut,
    summary="Cập nhật tiến độ xử lý và minh chứng hoàn thành sự cố hiện trường",
)
async def update_incident_status(
    id_or_code: str,
    to_status: str = Form(..., description="Trạng thái: IN_PROGRESS, RESOLVED, REJECTED, CLOSED"),
    note: str | None = Form(None, description="Ghi chú cập nhật tiến độ hoặc lý do từ chối"),
    proof_latitude: float | None = Form(None, ge=-90.0, le=90.0, description="Vĩ độ GPS nơi chụp ảnh minh chứng"),
    proof_longitude: float | None = Form(None, ge=-180.0, le=180.0, description="Kinh độ GPS nơi chụp ảnh minh chứng"),
    proof_image: UploadFile | None = File(None, description="Ảnh minh chứng sau khắc phục (bắt buộc khi chuyển sang RESOLVED)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN", "DISPATCHER", "TECHNICIAN"])),
) -> IncidentDetailOut:
    """
    Cập nhật trạng thái sự cố hiện trường theo quy trình (State Machine):
    - RBAC: Yêu cầu vai trò ADMIN, DISPATCHER hoặc TECHNICIAN.
    - Validate to_status thuộc {'IN_PROGRESS', 'RESOLVED', 'CONFIRMED', 'REOPENED', 'REJECTED', 'CLOSED'}.
    - Chặn cập nhật đối với sự cố đã ở trạng thái kết thúc ('CLOSED', 'REJECTED').
    - Chuyển sang 'IN_PROGRESS': chỉ cho phép khi trạng thái hiện tại là 'ASSIGNED' hoặc 'REOPENED'.
    - Chuyển sang 'RESOLVED': chỉ cho phép khi trạng thái hiện tại là 'IN_PROGRESS', bắt buộc có ảnh
      minh chứng sau sửa chữa (AFTER_PROOF). Làm mờ khuôn mặt/biển số xe (Nghị định 13) và lưu công khai.
    - Chuyển sang 'CONFIRMED': chỉ DISPATCHER hoặc ADMIN có quyền, chỉ cho phép từ 'RESOLVED' (duyệt nghiệm thu).
    - Chuyển sang 'REOPENED': chỉ DISPATCHER hoặc ADMIN có quyền, chỉ cho phép từ 'RESOLVED' (yêu cầu làm lại),
      đặt lại resolved_at = None.
    - Chuyển sang 'REJECTED': chỉ DISPATCHER hoặc ADMIN có quyền, chỉ cho phép từ 'SUBMITTED', 'TRIAGED', 'ASSIGNED',
      bắt buộc phải có ghi chú giải trình lý do.
    - Chuyển sang 'CLOSED': chỉ DISPATCHER hoặc ADMIN có quyền, chỉ cho phép từ 'CONFIRMED' với phiếu ẩn danh (citizen_id is None).
    - Ghi nhận biến động trạng thái vào IncidentHistory.
    """
    incident = await _resolve_incident(db, id_or_code, load_relations=True)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy sự cố với ID/mã phiếu '{id_or_code}'.",
        )

    allowed_statuses = {"TRIAGED", "IN_PROGRESS", "RESOLVED", "CONFIRMED", "REOPENED", "REJECTED", "CLOSED"}
    clean_to_status = to_status.strip().upper()
    if clean_to_status not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Trạng thái '{to_status}' không hợp lệ. Phải thuộc {allowed_statuses}.",
        )

    # 1. Kiểm tra vai trò và quyền sở hữu/đơn vị (403) TRƯỚC khi kiểm tra trạng thái nguồn (400)
    if clean_to_status in {"IN_PROGRESS", "RESOLVED"}:
        if current_user.role != "TECHNICIAN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Kỹ thuật viên hiện trường (TECHNICIAN) mới có quyền cập nhật trạng thái xử lý (IN_PROGRESS / RESOLVED).",
            )
        is_assigned_tech = (
            incident.assigned_technician_id is not None
            and incident.assigned_technician_id == current_user.id
        )
        is_same_dept_unassigned = (
            incident.assigned_technician_id is None
            and incident.assigned_department_id is not None
            and incident.assigned_department_id == current_user.department_id
        )
        if not (is_assigned_tech or is_same_dept_unassigned):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ kỹ thuật viên được giao hoặc thuộc cùng đơn vị phụ trách (khi chưa giao đích danh) mới có quyền xử lý sự cố này.",
            )
    elif clean_to_status == "TRIAGED":
        # Allow assigned/same-dept Technician (or IOC/Admin) to return misassigned ticket back to IOC queue
        if current_user.role == "TECHNICIAN":
            is_assigned_tech = (
                incident.assigned_technician_id is not None
                and incident.assigned_technician_id == current_user.id
            )
            is_same_dept_unassigned = (
                incident.assigned_technician_id is None
                and incident.assigned_department_id is not None
                and incident.assigned_department_id == current_user.department_id
            )
            if not (is_assigned_tech or is_same_dept_unassigned):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Chỉ kỹ thuật viên được giao mới có quyền chuyển trả sự cố này về trung tâm IOC.",
                )
        elif current_user.role not in {"ADMIN", "DISPATCHER"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền chuyển trả sự cố về hàng đợi điều phối IOC.",
            )
    else:
        if current_user.role not in {"ADMIN", "DISPATCHER"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Chỉ Điều phối viên (DISPATCHER) hoặc Quản trị viên (ADMIN) mới có quyền chuyển trạng thái sang '{clean_to_status}'.",
            )

    # 2. Kiểm tra trạng thái nguồn (400)
    if incident.status in {"CLOSED", "REJECTED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Không thể cập nhật trạng thái sự cố đã kết thúc (trạng thái hiện tại: '{incident.status}').",
        )

    now = datetime.now(timezone.utc)

    if clean_to_status == "TRIAGED":
        if incident.status not in {"ASSIGNED", "IN_PROGRESS", "REOPENED"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Chỉ có thể chuyển trả về IOC khi sự cố đang ở 'ASSIGNED', 'IN_PROGRESS' hoặc 'REOPENED' (hiện tại: '{incident.status}').",
            )
        if not note or not note.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bắt buộc phải nhập lý do khi chuyển trả sự cố về trung tâm IOC (ví dụ: sai chuyên môn).",
            )
        incident.assigned_technician_id = None
        incident.assigned_technician = None

    elif clean_to_status == "IN_PROGRESS":
        if incident.status not in {"ASSIGNED", "REOPENED"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Chỉ có thể chuyển sang 'IN_PROGRESS' khi sự cố đang ở trạng thái 'ASSIGNED' hoặc 'REOPENED' (trạng thái hiện tại: '{incident.status}').",
            )
        if not bool(getattr(current_user, "is_on_shift", False)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bạn đang ở trạng thái nghỉ ca. Vui lòng bật ca trực (Trực ban) trước khi nhận hoặc hoàn thành xử lý sự cố.",
            )
        if incident.assigned_technician_id is None:
            incident.assigned_technician_id = current_user.id
            incident.assigned_technician = current_user

    elif clean_to_status == "RESOLVED":
        if incident.status != "IN_PROGRESS":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Chỉ có thể chuyển sang 'RESOLVED' khi sự cố đang ở trạng thái 'IN_PROGRESS' (trạng thái hiện tại: '{incident.status}').",
            )
        if not bool(getattr(current_user, "is_on_shift", False)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bạn đang ở trạng thái nghỉ ca. Vui lòng bật ca trực (Trực ban) trước khi nhận hoặc hoàn thành xử lý sự cố.",
            )

        # Require a NEW AFTER_PROOF if the ticket was ever REOPENED
        reopen_times = [
            h.created_at
            for h in (incident.history or [])
            if getattr(h, "to_status", None) == "REOPENED" and getattr(h, "created_at", None) is not None
        ]
        latest_reopen_at = max(reopen_times) if reopen_times else None
        if latest_reopen_at is not None:
            has_existing_proof = any(
                getattr(m, "media_type", None) == "AFTER_PROOF"
                and getattr(m, "created_at", None) is not None
                and m.created_at >= latest_reopen_at
                for m in (incident.media or [])
            )
        else:
            has_existing_proof = any(
                getattr(m, "media_type", None) == "AFTER_PROOF" for m in (incident.media or [])
            )
        has_new_proof = proof_image is not None and bool(proof_image.filename)

        if not has_existing_proof and not has_new_proof:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bắt buộc phải tải lên hình ảnh minh chứng mới sau sửa chữa (AFTER_PROOF) để chuyển sang trạng thái RESOLVED.",
            )

        if has_new_proof:
            assert proof_image is not None
            proof_content = await proof_image.read()
            if not proof_content:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Tệp ảnh minh chứng rỗng. Vui lòng tải lên ảnh chụp hiện trường sau khắc phục.",
                )
            max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
            if len(proof_content) > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"Dung lượng tệp vượt quá giới hạn cho phép ({settings.MAX_UPLOAD_SIZE_MB}MB).",
                )

            # Anti-fraud: reject reusing original BEFORE image or any prior AFTER_PROOF hash
            proof_sha256 = compute_image_sha256(proof_content)
            raw_ai = dict(incident.ai_classification_raw) if isinstance(incident.ai_classification_raw, dict) else {}
            orig_sha256 = raw_ai.get("image_sha256")
            if isinstance(orig_sha256, str) and orig_sha256 and proof_sha256 == orig_sha256:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Ảnh minh chứng sau khắc phục không được trùng với ảnh hiện trường trước xử lý.",
                )
            prev_proof_meta = raw_ai.get("after_proof_verification")
            prior_proof_hashes: list[str] = []
            if isinstance(prev_proof_meta, dict):
                old_hashes = prev_proof_meta.get("prior_proof_hashes")
                if isinstance(old_hashes, list):
                    prior_proof_hashes = [str(h) for h in old_hashes if isinstance(h, str)]
                last_h = prev_proof_meta.get("image_sha256")
                if isinstance(last_h, str) and last_h and last_h not in prior_proof_hashes:
                    prior_proof_hashes.append(last_h)
            if latest_reopen_at is not None and proof_sha256 in prior_proof_hashes:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Ảnh minh chứng mới không được trùng với ảnh đã bị từ chối ở lần nghiệm thu trước.",
                )

            # Extract EXIF & compute GPS distance vs incident location for IOC Verification
            inc_coords = _extract_lat_lon(incident.location)
            proof_exif = extract_exif_metadata(
                proof_content,
                reported_lat=inc_coords[0] if inc_coords else None,
                reported_lon=inc_coords[1] if inc_coords else None,
                now=now,
            )
            gps_dist_m: int | None = None
            if inc_coords and proof_latitude is not None and proof_longitude is not None:
                gps_dist_m = _haversine_meters(proof_latitude, proof_longitude, inc_coords[0], inc_coords[1])
            proof_flags: list[str] = []
            if gps_dist_m is not None and gps_dist_m > 150:
                proof_flags.append(f"GPS kỹ thuật viên lệch {gps_dist_m}m so với tọa độ sự cố")
            if proof_exif["exif_gps_distance_m"] is not None and proof_exif["exif_gps_distance_m"] > 200:
                proof_flags.append(f"GPS EXIF ảnh sau xử lý lệch {proof_exif['exif_gps_distance_m']}m")
            if proof_exif["image_age_hours"] is not None and proof_exif["image_age_hours"] > 24:
                proof_flags.append(f"Ảnh sau xử lý chụp cách đây {int(round(proof_exif['image_age_hours']))} giờ")
            prior_proof_hashes.append(proof_sha256)
            raw_ai["after_proof_verification"] = {
                "image_sha256": proof_sha256,
                "prior_proof_hashes": prior_proof_hashes,
                "gps_distance_m": gps_dist_m,
                "exif_gps_distance_m": proof_exif["exif_gps_distance_m"],
                "image_age_hours": proof_exif["image_age_hours"],
                "flags": proof_flags,
            }
            incident.ai_classification_raw = raw_ai

            saved_filename = f"{incident.id.hex}_proof_{uuid4().hex[:8]}.jpg"

            private_dir, public_dir = _get_upload_dirs()
            temp_input_path = private_dir / f"tmp_{saved_filename}"
            target_proof_path = public_dir / saved_filename

            with open(temp_input_path, "wb") as f:
                f.write(proof_content)

            try:
                anonymize_image(temp_input_path, target_proof_path)
            except Exception as exc:
                target_proof_path.unlink(missing_ok=True)
                logger.exception("Anonymization failed for proof image %s: %s", temp_input_path, exc)
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Không thể xử lý hình ảnh minh chứng. Vui lòng kiểm tra định dạng ảnh hợp lệ.",
                )
            finally:
                temp_input_path.unlink(missing_ok=True)

            proof_media = IncidentMedia(
                incident_id=incident.id,
                media_type="AFTER_PROOF",
                file_url=f"/uploads/public/{saved_filename}",
                latitude=proof_latitude,
                longitude=proof_longitude,
                created_at=now,
            )
            db.add(proof_media)
            if incident.media is not None:
                incident.media.append(proof_media)

        incident.resolved_at = now

    elif clean_to_status == "CONFIRMED":
        if current_user.role not in {"ADMIN", "DISPATCHER"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Điều phối viên (DISPATCHER) hoặc Quản trị viên (ADMIN) mới có quyền duyệt nghiệm thu (CONFIRMED).",
            )
        if incident.status != "RESOLVED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Chỉ có thể duyệt nghiệm thu (CONFIRMED) khi sự cố đang ở trạng thái 'RESOLVED' (trạng thái hiện tại: '{incident.status}').",
            )

    elif clean_to_status == "REOPENED":
        if current_user.role not in {"ADMIN", "DISPATCHER"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Điều phối viên (DISPATCHER) hoặc Quản trị viên (ADMIN) mới có quyền yêu cầu làm lại (REOPENED).",
            )
        if incident.status != "RESOLVED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Chỉ có thể yêu cầu làm lại (REOPENED) khi sự cố đang ở trạng thái 'RESOLVED' (trạng thái hiện tại: '{incident.status}').",
            )
        incident.resolved_at = None
        incident.sla_due_at = calculate_sla_due_at(incident.priority, now)

    elif clean_to_status == "REJECTED":
        if current_user.role not in {"ADMIN", "DISPATCHER"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Điều phối viên (DISPATCHER) hoặc Quản trị viên (ADMIN) mới có quyền từ chối sự cố.",
            )
        if incident.status not in {"SUBMITTED", "TRIAGED", "ASSIGNED", "IN_PROGRESS"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Chỉ có thể từ chối sự cố khi đang ở trạng thái 'SUBMITTED', 'TRIAGED', 'ASSIGNED' hoặc 'IN_PROGRESS' (trạng thái hiện tại: '{incident.status}').",
            )
        if not note or not note.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bắt buộc phải cung cấp lý do giải trình khi từ chối sự cố (note).",
            )

    elif clean_to_status == "CLOSED":
        if current_user.role not in {"ADMIN", "DISPATCHER"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Điều phối viên (DISPATCHER) hoặc Quản trị viên (ADMIN) mới có quyền đóng sự cố.",
            )
        if incident.status != "CONFIRMED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Chỉ có thể đóng sự cố (CLOSED) khi đang ở trạng thái 'CONFIRMED' (trạng thái hiện tại: '{incident.status}').",
            )
        if incident.citizen_id is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Phiếu phản ánh có công dân sở hữu chỉ có thể đóng bởi chính công dân tạo phiếu thông qua bước xác nhận.",
            )

    old_status = incident.status
    incident.status = clean_to_status

    history_note = note.strip() if note and note.strip() else f"Cập nhật trạng thái sự cố sang {clean_to_status}"
    history = IncidentHistory(
        incident_id=incident.id,
        actor_id=current_user.id,
        from_status=old_status,
        to_status=clean_to_status,
        note=history_note,
        created_at=now,
    )
    db.add(history)
    db.add(incident)
    await db.commit()

    reload_stmt = (
        select(Incident)
        .where(Incident.id == incident.id)
        .options(
            selectinload(Incident.category),
            selectinload(Incident.assigned_department),
            selectinload(Incident.assigned_technician),
            selectinload(Incident.media),
            selectinload(Incident.history),
            selectinload(Incident.feedback),
        )
    )
    loaded_res = await db.execute(reload_stmt)
    loaded_incident = loaded_res.scalar_one_or_none()
    if not loaded_incident:
        loaded_incident = incident
    else:
        if loaded_incident.category is None and incident.category is not None:
            loaded_incident.category = incident.category
        if loaded_incident.assigned_department is None and incident.assigned_department is not None:
            loaded_incident.assigned_department = incident.assigned_department
        if loaded_incident.assigned_technician is None and incident.assigned_technician is not None:
            loaded_incident.assigned_technician = incident.assigned_technician
        if loaded_incident.media is None and incident.media is not None:
            loaded_incident.media = incident.media

    coords = _extract_lat_lon(loaded_incident.location)
    if coords:
        setattr(loaded_incident, "latitude", coords[0])
        setattr(loaded_incident, "longitude", coords[1])
    elif hasattr(incident, "latitude") and hasattr(incident, "longitude"):
        setattr(loaded_incident, "latitude", getattr(incident, "latitude"))
        setattr(loaded_incident, "longitude", getattr(incident, "longitude"))

    if loaded_incident.history is not None and history not in loaded_incident.history:
        loaded_incident.history.append(history)

    detail_out = IncidentDetailOut.model_validate(loaded_incident)
    return _apply_incident_detail_privacy(detail_out, current_user, mask_contact_and_media=True)


@router.post(
    "/{id_or_code}/feedback",
    response_model=IncidentFeedbackOut,
    status_code=status.HTTP_201_CREATED,
    summary="Đánh giá mức độ hài lòng hoặc khiếu nại mở lại sự cố sau khắc phục",
)
async def submit_incident_feedback(
    id_or_code: str,
    payload: IncidentFeedbackCreateIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> IncidentFeedbackOut:
    """
    Công dân xác nhận hoàn tất (CONFIRM) hoặc khiếu nại mở lại (DISPUTE) sự cố:
    - Bắt buộc người dùng đã đăng nhập (current_user) và phải là chủ phiếu (incident.citizen_id == current_user.id).
    - Tải sự cố theo UUID hoặc ticket_code với đầy đủ quan hệ selectinload.
    - Sự cố bắt buộc đang ở trạng thái CONFIRMED. Nếu không: 400 Bad Request.
    - Kiểm tra sự cố chưa có feedback trước đó (incident.feedback is not None): Nếu có: 400 Bad Request.
    - Tạo bản ghi IncidentFeedback (rating từ 1 đến 5 sao là tùy chọn).
    - Nếu action == "CONFIRM":
        - Chuyển status sang CLOSED (không phụ thuộc số sao).
        - Ghi nhận IncidentHistory.
    - Nếu action == "DISPUTE":
        - Bắt buộc có comment (lý do khiếu nại).
        - Chuyển status sang REOPENED, đặt lại resolved_at = None.
        - Ghi nhận IncidentHistory.
    - db.commit() và trả về IncidentFeedbackOut.
    """
    incident = await _resolve_incident(db, id_or_code, load_relations=True)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy sự cố với ID/mã phiếu '{id_or_code}'.",
        )

    if incident.citizen_id is None or incident.citizen_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ công dân tạo phiếu phản ánh mới có quyền xác nhận hoặc khiếu nại sự cố này.",
        )

    if incident.status != "CONFIRMED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chỉ có thể xác nhận hoặc khiếu nại đối với sự cố đã được điều phối viên duyệt nghiệm thu (trạng thái CONFIRMED).",
        )

    now = datetime.now(timezone.utc)
    if incident.feedback is not None:
        feedback = incident.feedback
        feedback.citizen_id = current_user.id
        if payload.rating is not None:
            feedback.rating = payload.rating
        if payload.comment is not None:
            feedback.comment = payload.comment
        db.add(feedback)
    else:
        feedback = IncidentFeedback(
            id=uuid4(),
            incident_id=incident.id,
            citizen_id=current_user.id,
            rating=payload.rating,
            comment=payload.comment,
            created_at=now,
        )
        db.add(feedback)
        incident.feedback = feedback

    rating_label = f" ({payload.rating} sao)" if payload.rating is not None else ""
    if payload.action == "CONFIRM":
        old_status = incident.status
        incident.status = "CLOSED"
        history = IncidentHistory(
            incident_id=incident.id,
            actor_id=current_user.id,
            from_status=old_status,
            to_status="CLOSED",
            note=f"Công dân xác nhận đóng phiếu{rating_label}: {payload.comment or 'Đồng ý nghiệm thu'}",
            created_at=now,
        )
    else:
        if not payload.comment or not payload.comment.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bắt buộc phải nhập lý do khi khiếu nại mở lại phiếu (action='DISPUTE').",
            )
        old_status = incident.status
        incident.status = "REOPENED"
        incident.resolved_at = None
        incident.sla_due_at = calculate_sla_due_at(incident.priority, now)
        history = IncidentHistory(
            incident_id=incident.id,
            actor_id=current_user.id,
            from_status=old_status,
            to_status="REOPENED",
            note=f"Công dân khiếu nại mở lại{rating_label}: {payload.comment.strip()}",
            created_at=now,
        )

    db.add(history)
    if incident.history is not None and history not in incident.history:
        incident.history.append(history)

    db.add(incident)
    await db.commit()

    return IncidentFeedbackOut.model_validate(feedback)


@router.get(
    "",
    response_model=IncidentListOut,
    summary="Tra cứu danh sách sự cố phân trang và lọc",
)
@router.get(
    "/",
    response_model=IncidentListOut,
    include_in_schema=False,
)
async def list_incidents(
    page: int = Query(1, ge=1, description="Số trang (bắt đầu từ 1)"),
    page_size: int = Query(20, ge=1, le=100, description="Số lượng mục trên mỗi trang"),
    incident_status: list[str] | None = Query(None, alias="status", description="Lọc theo một hoặc nhiều trạng thái sự cố"),
    priority: list[str] | None = Query(None, description="Lọc theo một hoặc nhiều mức độ ưu tiên"),
    q: str | None = Query(None, description="Từ khóa tìm kiếm theo mã phiếu, tên đường hoặc tiêu đề"),
    assigned_technician_id: UUID | None = Query(None, description="Lọc theo ID kỹ thuật viên phụ trách"),
    assigned_department_id: UUID | None = Query(None, description="Lọc theo ID đơn vị phụ trách"),
    mine: bool = Query(False, description="Chỉ lấy các phiếu phản ánh của công dân đang đăng nhập"),
    district: str | None = Query(None, description="Lọc theo quận/huyện"),
    category_code: str | None = Query(None, description="Lọc theo mã danh mục sự cố"),
    category_id: UUID | None = Query(None, description="Lọc theo ID danh mục sự cố"),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
) -> IncidentListOut:
    """
    Tra cứu danh sách sự cố có phân trang, hỗ trợ lọc theo nhiều trạng thái, mức độ ưu tiên,
    từ khóa (mã phiếu, tên đường, tiêu đề), kỹ thuật viên phụ trách, phiếu của tôi, quận/huyện và danh mục.
    """
    if mine and current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để tra cứu danh sách phản ánh của bạn (mine=true).",
            headers={"WWW-Authenticate": "Bearer"},
        )

    parsed_statuses: list[str] = []
    if incident_status:
        for raw_st in incident_status:
            for part in raw_st.split(","):
                clean_part = part.strip().upper()
                if clean_part:
                    parsed_statuses.append(clean_part)

    parsed_priorities: list[str] = []
    if priority:
        for raw_pr in priority:
            for part in raw_pr.split(","):
                clean_part = part.strip().upper()
                if clean_part:
                    parsed_priorities.append(clean_part)

    clean_q = q.strip() if q and q.strip() else None

    def _apply_filters(stmt):
        if category_code:
            stmt = stmt.join(Category, Incident.category_id == Category.id).where(Category.code == category_code)
        if category_id:
            stmt = stmt.where(Incident.category_id == category_id)
        if len(parsed_statuses) == 1:
            stmt = stmt.where(Incident.status == parsed_statuses[0])
        elif len(parsed_statuses) > 1:
            stmt = stmt.where(Incident.status.in_(parsed_statuses))
        if len(parsed_priorities) == 1:
            stmt = stmt.where(Incident.priority == parsed_priorities[0])
        elif len(parsed_priorities) > 1:
            stmt = stmt.where(Incident.priority.in_(parsed_priorities))
        if district:
            stmt = stmt.where(Incident.district == district)
        if assigned_technician_id is not None:
            stmt = stmt.where(Incident.assigned_technician_id == assigned_technician_id)
        if assigned_department_id is not None:
            stmt = stmt.where(Incident.assigned_department_id == assigned_department_id)
        if mine and current_user is not None:
            stmt = stmt.where(Incident.citizen_id == current_user.id)
        if clean_q:
            pattern = f"%{clean_q}%"
            stmt = stmt.where(
                or_(
                    Incident.ticket_code.ilike(pattern),
                    Incident.address_text.ilike(pattern),
                    Incident.title.ilike(pattern),
                )
            )
        return stmt

    count_stmt = _apply_filters(select(func.count(Incident.id)))
    total_res = await db.execute(count_stmt)
    total = total_res.scalar() or 0

    items_stmt = _apply_filters(
        select(Incident).options(
            selectinload(Incident.category),
            selectinload(Incident.assigned_department),
            selectinload(Incident.media),
            selectinload(Incident.history),
        )
    )

    items_stmt = (
        items_stmt.order_by(Incident.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    items_res = await db.execute(items_stmt)
    incidents = items_res.scalars().all()
    items = [
        _apply_incident_out_privacy(
            IncidentOut.model_validate(inc),
            getattr(inc, "citizen_id", None),
            current_user,
        )
        for inc in incidents
    ]

    return IncidentListOut(
        total=total,
        items=items,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/map",
    response_model=IncidentMapFeatureCollectionOut,
    summary="Bản đồ không gian sự cố đô thị chuẩn GeoJSON (RFC 7946)",
)
async def get_incidents_map(
    district: str | None = Query(None, description="Lọc theo quận/huyện tại Đà Nẵng"),
    category_code: str | None = Query(None, description="Lọc theo mã danh mục sự cố"),
    incident_status: str | None = Query(None, alias="status", description="Lọc theo trạng thái cụ thể"),
    db: AsyncSession = Depends(get_db),
) -> IncidentMapFeatureCollectionOut:
    """
    Truy xuất danh sách sự cố phục vụ hiển thị trên bản đồ số GIS theo định dạng GeoJSON FeatureCollection.
    Tọa độ hình học tuân thủ RFC 7946: Point [longitude, latitude].
    Mặc định loại trừ các sự cố đã đóng (CLOSED) hoặc bị từ chối (REJECTED).
    """
    stmt = (
        select(Incident)
        .options(
            selectinload(Incident.category),
            selectinload(Incident.media),
        )
    )

    if incident_status:
        stmt = stmt.where(Incident.status == incident_status)
    else:
        stmt = stmt.where(Incident.status.notin_(["CLOSED", "REJECTED"]))

    if district:
        stmt = stmt.where(func.lower(Incident.district) == district.strip().lower())

    if category_code:
        stmt = stmt.join(Category, Incident.category_id == Category.id).where(Category.code == category_code)

    stmt = stmt.order_by(Incident.created_at.desc())
    result = await db.execute(stmt)
    incidents = result.scalars().all()

    features: list[IncidentMapFeature] = []
    for inc in incidents:
        coords = _extract_lat_lon(inc.location)
        if not coords and getattr(inc, "latitude", None) is not None and getattr(inc, "longitude", None) is not None:
            coords = (float(inc.latitude), float(inc.longitude))
        if not coords:
            continue
        latitude, longitude = coords
        geom = IncidentMapGeometry(coordinates=[longitude, latitude])
        props = IncidentMapProperties.model_validate(inc)
        features.append(IncidentMapFeature(geometry=geom, properties=props))

    return IncidentMapFeatureCollectionOut(features=features)


@router.get(
    "/analytics/summary",
    response_model=IncidentAnalyticsSummaryOut,
    summary="Thống kê tổng quan điều hành IOC và chỉ số KPI/SLA sự cố",
)
async def get_incidents_analytics_summary(
    from_date: datetime | None = Query(None, description="Từ ngày (mặc định không giới hạn)"),
    to_date: datetime | None = Query(None, description="Đến ngày (mặc định không giới hạn)"),
    db: AsyncSession = Depends(get_db),
) -> IncidentAnalyticsSummaryOut:
    """
    Tổng hợp dữ liệu điều hành trung tâm chỉ huy IOC:
    - Tổng số sự cố.
    - Phân bổ theo 8 trạng thái quy trình xử lý.
    - Phân bổ theo 4 mức ưu tiên xử lý.
    - Phân bổ theo quận/huyện tại TP Đà Nẵng.
    - Tỷ lệ tuân thủ cam kết chất lượng dịch vụ (SLA).
    """
    conditions = []
    if from_date is not None:
        if from_date.tzinfo is None:
            from_date = from_date.replace(tzinfo=timezone.utc)
        conditions.append(Incident.created_at >= from_date)
    if to_date is not None:
        if to_date.tzinfo is None:
            to_date = to_date.replace(tzinfo=timezone.utc)
        conditions.append(Incident.created_at <= to_date)

    # 1. Total incidents
    total_stmt = select(func.count(Incident.id))
    if conditions:
        total_stmt = total_stmt.where(*conditions)
    total_res = await db.execute(total_stmt)
    total_incidents = total_res.scalar() or 0

    # 2. Status distribution (9 states initialized to 0)
    by_status: dict[str, int] = {
        "SUBMITTED": 0,
        "TRIAGED": 0,
        "ASSIGNED": 0,
        "IN_PROGRESS": 0,
        "RESOLVED": 0,
        "CONFIRMED": 0,
        "CLOSED": 0,
        "REJECTED": 0,
        "REOPENED": 0,
    }
    status_stmt = select(Incident.status, func.count(Incident.id))
    if conditions:
        status_stmt = status_stmt.where(*conditions)
    status_stmt = status_stmt.group_by(Incident.status)
    status_res = await db.execute(status_stmt)
    for st, count in status_res.all():
        if st is not None:
            by_status[st] = count

    # 3. Priority distribution (4 priority levels initialized to 0)
    by_priority: dict[str, int] = {
        "LOW": 0,
        "NORMAL": 0,
        "HIGH": 0,
        "EMERGENCY": 0,
    }
    prio_stmt = select(Incident.priority, func.count(Incident.id))
    if conditions:
        prio_stmt = prio_stmt.where(*conditions)
    prio_stmt = prio_stmt.group_by(Incident.priority)
    prio_res = await db.execute(prio_stmt)
    for pr, count in prio_res.all():
        if pr is not None:
            by_priority[pr] = count

    # 4. District distribution
    by_district: dict[str, int] = {}
    dist_stmt = (
        select(Incident.district, func.count(Incident.id))
        .where(Incident.district.isnot(None))
    )
    if conditions:
        dist_stmt = dist_stmt.where(*conditions)
    dist_stmt = dist_stmt.group_by(Incident.district)
    dist_res = await db.execute(dist_stmt)
    for d, count in dist_res.all():
        if d:
            by_district[d] = count

    # 5. SLA compliance metrics
    sla_stmt = (
        select(Incident.status, Incident.sla_due_at, Incident.resolved_at)
        .where(Incident.sla_due_at.isnot(None))
    )
    if conditions:
        sla_stmt = sla_stmt.where(*conditions)
    sla_res = await db.execute(sla_stmt)
    sla_rows = sla_res.all()

    now = datetime.now(timezone.utc)
    on_time_count = 0
    overdue_count = 0
    for inc_status, sla_due_at, resolved_at in sla_rows:
        sla_tz = sla_due_at if sla_due_at.tzinfo else sla_due_at.replace(tzinfo=timezone.utc)
        res_tz = (resolved_at if resolved_at.tzinfo else resolved_at.replace(tzinfo=timezone.utc)) if resolved_at else None

        if inc_status in ("RESOLVED", "CONFIRMED", "CLOSED"):
            if res_tz is not None:
                if res_tz <= sla_tz:
                    on_time_count += 1
                else:
                    overdue_count += 1
            else:
                if now <= sla_tz:
                    on_time_count += 1
                else:
                    overdue_count += 1
        elif inc_status not in ("RESOLVED", "CONFIRMED", "CLOSED", "REJECTED"):
            if now > sla_tz:
                overdue_count += 1

    total_evaluated = on_time_count + overdue_count
    compliance_rate = round((on_time_count / total_evaluated) * 100.0, 1) if total_evaluated > 0 else 100.0
    sla_compliance: dict[str, object] = {
        "within_sla": on_time_count,
        "breached_sla": overdue_count,
        "compliance_rate": compliance_rate,
    }

    # 6. Average resolution time (minutes from created_at to resolved_at)
    res_time_stmt = (
        select(Incident.created_at, Incident.resolved_at)
        .where(Incident.resolved_at.isnot(None), Incident.created_at.isnot(None))
    )
    if conditions:
        res_time_stmt = res_time_stmt.where(*conditions)
    res_time_rows = (await db.execute(res_time_stmt)).all()
    durations_minutes: list[float] = []
    for cre_at, res_at in res_time_rows:
        if cre_at is not None and res_at is not None:
            cre_tz = cre_at if cre_at.tzinfo else cre_at.replace(tzinfo=timezone.utc)
            res_tz = res_at if res_at.tzinfo else res_at.replace(tzinfo=timezone.utc)
            diff_min = (res_tz - cre_tz).total_seconds() / 60.0
            if diff_min >= 0:
                durations_minutes.append(diff_min)
    avg_resolution_time_minutes = (
        round(sum(durations_minutes) / len(durations_minutes), 1)
        if durations_minutes
        else 0.0
    )

    # 7. Citizen satisfaction rating & score (scale 100)
    rating_stmt = (
        select(IncidentFeedback.rating)
        .join(Incident, IncidentFeedback.incident_id == Incident.id)
        .where(IncidentFeedback.rating.isnot(None))
    )
    if conditions:
        rating_stmt = rating_stmt.where(*conditions)
    rating_values = [
        int(r) for r in (await db.execute(rating_stmt)).scalars().all() if r is not None
    ]
    avg_satisfaction_rating = (
        round(sum(rating_values) / len(rating_values), 2) if rating_values else 0.0
    )
    satisfaction_score = round(avg_satisfaction_rating * 20.0, 1) if rating_values else 0.0

    # 8. Completion rate by district ("completed" counts CONFIRMED and CLOSED)
    dist_status_stmt = (
        select(Incident.district, Incident.status, func.count(Incident.id))
        .where(Incident.district.isnot(None))
    )
    if conditions:
        dist_status_stmt = dist_status_stmt.where(*conditions)
    dist_status_stmt = dist_status_stmt.group_by(Incident.district, Incident.status)
    dist_status_rows = (await db.execute(dist_status_stmt)).all()

    completed_by_district: dict[str, int] = {d: 0 for d in by_district}
    for d, st, cnt in dist_status_rows:
        if d and st in {"CONFIRMED", "CLOSED"}:
            completed_by_district[d] = completed_by_district.get(d, 0) + int(cnt)

    completion_rate_by_district: dict[str, float] = {}
    for d, total_d in by_district.items():
        comp_d = completed_by_district.get(d, 0)
        completion_rate_by_district[d] = round((comp_d / total_d) * 100.0, 1) if total_d > 0 else 0.0

    return IncidentAnalyticsSummaryOut(
        total_incidents=total_incidents,
        by_status=by_status,
        by_priority=by_priority,
        by_district=by_district,
        sla_compliance=sla_compliance,
        avg_resolution_time_minutes=avg_resolution_time_minutes,
        avg_satisfaction_rating=avg_satisfaction_rating,
        satisfaction_score=satisfaction_score,
        completion_rate_by_district=completion_rate_by_district,
    )


@router.get(
    "/analytics/export",
    summary="Xuất báo cáo thống kê sự cố định dạng CSV (UTF-8 BOM cho Excel)",
)
async def export_incidents_csv(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["DISPATCHER", "ADMIN"])),
):
    """Xuất danh sách sự cố hiện trường ra tệp CSV hỗ trợ mở trực tiếp trên Excel không lỗi font tiếng Việt."""
    import csv
    import io
    from fastapi.responses import Response

    stmt = (
        select(Incident)
        .options(selectinload(Incident.category), selectinload(Incident.assigned_department))
        .order_by(Incident.created_at.desc())
    )
    rows = (await db.execute(stmt)).scalars().all()

    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Ma_Phieu",
            "Tieu_De",
            "Danh_Muc",
            "Muc_Do",
            "Trang_Thai",
            "Quan_Huyen",
            "Dia_Chi",
            "Don_Vi_Xu_Ly",
            "Ngay_Tao",
            "Han_SLA",
        ]
    )
    for inc in rows:
        writer.writerow(
            [
                inc.incident_code if hasattr(inc, "incident_code") else inc.ticket_code,
                inc.title,
                inc.category.name if inc.category else "",
                inc.priority,
                inc.status,
                inc.district or "",
                inc.address_text or "",
                inc.assigned_department.name if inc.assigned_department else "",
                inc.created_at.isoformat() if inc.created_at else "",
                inc.sla_due_at.isoformat() if inc.sla_due_at else "",
            ]
        )

    return Response(
        content=buf.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="danang_incidents_report.csv"'},
    )


@router.get(
    "/{id_or_code}/trust",
    response_model=IncidentTrustOut,
    summary="Đánh giá độ tin cậy người báo cáo & xác thực ảnh hiện trường (DISPATCHER, ADMIN)",
)
async def get_incident_trust(
    id_or_code: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["DISPATCHER", "ADMIN"])),
) -> IncidentTrustOut:
    """Tổng hợp điểm tin cậy (0-100) từ lịch sử người gửi, EXIF ảnh, trùng ảnh và đánh giá AI."""
    incident = await _resolve_incident(db, id_or_code, load_relations=False)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy sự cố '{id_or_code}'.",
        )

    total_reports = 0
    verified_reports = 0
    rejected_reports = 0
    verified_statuses = {"ASSIGNED", "IN_PROGRESS", "RESOLVED", "CONFIRMED", "CLOSED"}

    if incident.citizen_id is not None:
        hist_stmt = (
            select(Incident)
            .options(selectinload(Incident.history))
            .where(Incident.id != incident.id, Incident.citizen_id == incident.citizen_id)
        )
        past_incidents = list((await db.execute(hist_stmt)).scalars().all())
        total_reports = len(past_incidents)
        verified_reports = sum(1 for pi in past_incidents if pi.status in verified_statuses)
        rejected_reports = sum(
            1
            for pi in past_incidents
            if pi.status == "REJECTED"
            and not any(
                getattr(h, "to_status", None) == "REJECTED"
                and getattr(h, "actor_id", None) == incident.citizen_id
                for h in (getattr(pi, "history", None) or [])
            )
        )

    raw_ai = incident.ai_classification_raw if isinstance(incident.ai_classification_raw, dict) else {}
    exif_meta = raw_ai.get("exif_meta") if isinstance(raw_ai.get("exif_meta"), dict) else None
    dup_ticket = (
        str(raw_ai["duplicate_image_ticket"])
        if raw_ai.get("duplicate_image_ticket")
        else None
    )
    is_auth_raw = raw_ai.get("is_authentic_scene")
    is_authentic_scene = is_auth_raw if isinstance(is_auth_raw, bool) else None
    auth_note = str(raw_ai["authenticity_note"]) if raw_ai.get("authenticity_note") else None

    result = evaluate_incident_trust(
        reporter_total_reports=total_reports,
        reporter_verified_reports=verified_reports,
        reporter_rejected_reports=rejected_reports,
        duplicate_count=int(incident.duplicate_count or 0),
        exif_meta=exif_meta,
        duplicate_image_ticket=dup_ticket,
        is_authentic_scene=is_authentic_scene,
        authenticity_note=auth_note,
    )
    return IncidentTrustOut(
        incident_id=incident.id,
        ticket_code=incident.ticket_code,
        **result,
    )


@router.post(
    "/{id_or_code}/notes",
    response_model=IncidentDetailOut,
    summary="Công dân hoặc Điều phối viên gửi ghi chú bổ sung cho sự cố",
)
async def add_incident_note(
    id_or_code: str,
    body: IncidentNoteCreateIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> IncidentDetailOut:
    """Lưu ghi chú bổ sung vào incident_history để công dân và IOC trao đổi xuyên suốt."""
    incident = await _resolve_incident(db, id_or_code, load_relations=False)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy sự cố '{id_or_code}'.",
        )

    if current_user.role not in ("ADMIN", "DISPATCHER") and incident.citizen_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền gửi ghi chú cho sự cố này.",
        )

    history_entry = IncidentHistory(
        incident_id=incident.id,
        actor_id=current_user.id,
        from_status=incident.status,
        to_status=incident.status,
        note=body.note.strip(),
    )
    db.add(history_entry)
    await db.commit()

    refreshed = await _resolve_incident(db, incident.id, load_relations=True)
    detail_out = IncidentDetailOut.model_validate(refreshed)
    return _apply_incident_detail_privacy(detail_out, current_user, mask_contact_and_media=True)


@router.post(
    "/{id_or_code}/cancel",
    response_model=IncidentDetailOut,
    summary="Công dân tự hủy phản ánh khi đang ở trạng thái Mới tiếp nhận (SUBMITTED)",
)
async def cancel_incident(
    id_or_code: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> IncidentDetailOut:
    """Cho phép chủ phiếu (hoặc ADMIN) hủy phản ánh trước khi được phân loại/xử lý."""
    incident = await _resolve_incident(db, id_or_code, load_relations=False)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy sự cố '{id_or_code}'.",
        )

    if current_user.role != "ADMIN" and incident.citizen_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn chỉ có thể hủy phản ánh do chính mình gửi.",
        )

    if incident.status not in {"SUBMITTED", "TRIAGED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chỉ có thể hủy phản ánh khi đang ở trạng thái Mới tiếp nhận hoặc Chờ điều phối.",
        )

    old_cancel_status = incident.status
    incident.status = "REJECTED"
    db.add(incident)
    db.add(
        IncidentHistory(
            incident_id=incident.id,
            actor_id=current_user.id,
            from_status=old_cancel_status,
            to_status="REJECTED",
            note="Công dân tự hủy phản ánh",
        )
    )
    await db.commit()

    refreshed = await _resolve_incident(db, incident.id, load_relations=True)
    detail_out = IncidentDetailOut.model_validate(refreshed)
    return _apply_incident_detail_privacy(detail_out, current_user, mask_contact_and_media=True)


@router.get(
    "/{id_or_code}",
    response_model=IncidentDetailOut,
    summary="Tra cứu chi tiết sự cố theo mã phiếu hoặc UUID",
)
async def get_incident_by_ticket_code(
    id_or_code: str,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
) -> IncidentDetailOut:
    """
    Tra cứu chi tiết sự cố theo mã phiếu tra cứu công khai (ví dụ DN-202610-A1B2) hoặc UUID.
    Che giấu thông tin liên hệ người dân (PII masking) và ảnh gốc BEFORE_ORIGINAL nếu người gọi không phải ADMIN hoặc DISPATCHER.
    """
    clean_code = id_or_code.strip()
    incident = await _resolve_incident(db, clean_code, load_relations=True)

    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy sự cố với mã phiếu '{clean_code}'.",
        )

    detail_out = IncidentDetailOut.model_validate(incident)
    return _apply_incident_detail_privacy(detail_out, current_user, mask_contact_and_media=True)
