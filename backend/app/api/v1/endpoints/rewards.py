"""Citizen Rewards, Honor Leaderboard & Admin Verification API endpoints."""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_current_user_optional, require_roles
from app.core.config import settings
from app.core.database import get_db
from app.models.incident import Incident
from app.models.reward import CitizenRewardTier, RewardCatalogItem, RewardRedemption
from app.models.user import User
from app.schemas.incident import abbreviate_person_name
from app.schemas.reward import (
    CitizenTierOut,
    LeaderboardEntryOut,
    LeaderboardOut,
    MyRewardsSummaryOut,
    PointLedgerItemOut,
    RedemptionUseIn,
    RewardCatalogCreateIn,
    RewardCatalogItemOut,
    RewardCatalogUpdateIn,
    RewardRedeemIn,
    RewardRedemptionOut,
    TierConfigOut,
    TiersUpdateIn,
)
from app.services.rewards import (
    DEFAULT_TIERS,
    REWARD_CATALOG,
    REWARD_CATALOG_BY_CODE,
    aggregate_citizen_points,
    generate_voucher_code,
)

router = APIRouter(prefix="/rewards", tags=["Citizen Rewards & Leaderboard"])

_ALLOWED_IMAGE_TYPES: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
_MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _period_cutoff(period: Literal["month", "quarter", "all"]) -> datetime | None:
    now = datetime.now(timezone.utc)
    if period == "month":
        return now - timedelta(days=30)
    if period == "quarter":
        return now - timedelta(days=90)
    return None


def _format_display_name(full_name: str, is_self: bool = False) -> str:
    """Always mask other citizens' names on public/shared leaderboard per Decree 13."""
    if is_self:
        return full_name
    return abbreviate_person_name(full_name) or "Công dân Đà Nẵng"


def _effective_status(redemption: RewardRedemption, now: datetime | None = None) -> str:
    cur_status = (redemption.status or "ISSUED").upper()
    if cur_status == "ISSUED" and redemption.expires_at is not None:
        ref = now or datetime.now(timezone.utc)
        exp = redemption.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < ref:
            return "EXPIRED"
    return cur_status


def _serialize_redemption(
    r: RewardRedemption,
    citizen_name: str | None = None,
    now: datetime | None = None,
) -> RewardRedemptionOut:
    return RewardRedemptionOut(
        id=r.id,
        user_id=r.user_id,
        reward_code=r.reward_code,
        reward_name=r.reward_name,
        points_cost=r.points_cost,
        voucher_code=r.voucher_code,
        status=_effective_status(r, now=now),
        partner_name=r.partner_name,
        image_url=r.image_url,
        usage_instructions=r.usage_instructions,
        expires_at=r.expires_at,
        used_at=r.used_at,
        used_note=r.used_note,
        citizen_name=citizen_name,
        created_at=r.created_at,
    )


async def _load_tiers(db: AsyncSession) -> list[dict[str, object]]:
    """Load honor tiers from PostgreSQL, auto-seeding defaults if table is empty."""
    rows = list(
        (
            await db.execute(
                select(CitizenRewardTier).order_by(
                    CitizenRewardTier.min_points.asc(), CitizenRewardTier.sort_order.asc()
                )
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        seeded: list[CitizenRewardTier] = []
        for idx, t in enumerate(DEFAULT_TIERS, start=1):
            obj = CitizenRewardTier(
                code=t["code"],
                name=t["name"],
                min_points=t["min_points"],
                badge_color=t["badge_color"],
                perks=t["perks"],
                sort_order=idx,
            )
            db.add(obj)
            seeded.append(obj)
        await db.commit()
        for obj in seeded:
            await db.refresh(obj)
        rows = seeded

    return [
        {
            "id": r.id,
            "code": r.code,
            "name": r.name,
            "min_points": r.min_points,
            "badge_color": r.badge_color,
            "perks": r.perks,
            "sort_order": r.sort_order,
        }
        for r in rows
    ]


async def _load_catalog(
    db: AsyncSession, active_only: bool = True
) -> list[RewardCatalogItem]:
    """Load reward catalog items from PostgreSQL, auto-seeding defaults if table is empty."""
    all_rows = list(
        (
            await db.execute(
                select(RewardCatalogItem).order_by(
                    RewardCatalogItem.sort_order.asc(), RewardCatalogItem.points_cost.asc()
                )
            )
        )
        .scalars()
        .all()
    )
    if not all_rows:
        seeded: list[RewardCatalogItem] = []
        for item in REWARD_CATALOG:
            obj = RewardCatalogItem(
                code=item["code"],
                name=item["name"],
                description=item["description"],
                partner_name=item["partner_name"],
                points_cost=item["points_cost"],
                category=item["category"],
                image_url=item["image_url"],
                usage_instructions=item["usage_instructions"],
                stock_quantity=item["stock_quantity"],
                valid_days=item["valid_days"],
                is_printable_certificate=item["is_printable_certificate"],
                is_active=item["is_active"],
                sort_order=item["sort_order"],
            )
            db.add(obj)
            seeded.append(obj)
        await db.commit()
        for obj in seeded:
            await db.refresh(obj)
        all_rows = seeded

    if active_only:
        return [r for r in all_rows if r.is_active]
    return all_rows


async def _compute_ranked_entries(
    db: AsyncSession,
    period: Literal["month", "quarter", "all"] = "all",
    district: str | None = None,
    current_user: User | None = None,
    tiers: list[dict[str, object]] | None = None,
) -> list[LeaderboardEntryOut]:
    active_tiers = tiers if tiers is not None else await _load_tiers(db)
    cutoff = _period_cutoff(period)
    stmt = (
        select(Incident)
        .options(selectinload(Incident.history))
        .where(Incident.citizen_id.is_not(None))
    )
    if cutoff is not None:
        stmt = stmt.where(Incident.created_at >= cutoff)
    if district and district.strip() and district.strip() != "Tất cả":
        stmt = stmt.where(Incident.district.ilike(f"%{district.strip()}%"))

    incidents = list((await db.execute(stmt)).scalars().all())
    by_user: dict[UUID, list[Incident]] = defaultdict(list)
    for inc in incidents:
        if inc.citizen_id is not None:
            by_user[inc.citizen_id].append(inc)

    user_ids = list(by_user.keys())
    if not user_ids:
        return []

    users_res = await db.execute(
        select(User).where(User.id.in_(user_ids), User.role == "CITIZEN")
    )
    users_by_id = {u.id: u for u in users_res.scalars().all()}

    raw_rows: list[tuple[int, int, float, UUID, LeaderboardEntryOut]] = []

    for uid, user_incidents in by_user.items():
        user_obj = users_by_id.get(uid)
        if not user_obj or user_obj.is_locked:
            continue

        summary = aggregate_citizen_points(
            user_incidents, total_redeemed_points=0, tiers=active_tiers
        )
        if summary["verified_reports"] == 0 and summary["lifetime_points"] == 0:
            continue

        districts = [
            inc.district.strip()
            for inc in user_incidents
            if inc.district and inc.district.strip()
        ]
        top_district = Counter(districts).most_common(1)[0][0] if districts else None

        is_me = current_user is not None and current_user.id == uid
        entry = LeaderboardEntryOut(
            rank=0,
            user_id=uid,
            display_name=_format_display_name(user_obj.full_name, is_self=is_me),
            tier_code=summary["tier"]["code"],
            tier_name=summary["tier"]["name"],
            badge_color=summary["tier"]["badge_color"],
            verified_reports=summary["verified_reports"],
            rejected_reports=summary["rejected_reports"],
            accuracy_rate=summary["accuracy_rate"],
            lifetime_points=summary["lifetime_points"],
            top_district=top_district,
            is_current_user=is_me,
        )
        raw_rows.append(
            (
                summary["lifetime_points"],
                summary["verified_reports"],
                summary["accuracy_rate"],
                uid,
                entry,
            )
        )

    raw_rows.sort(key=lambda r: (-r[0], -r[1], -r[2], str(r[3])))
    ranked: list[LeaderboardEntryOut] = []
    for idx, (_, _, _, _, entry) in enumerate(raw_rows, start=1):
        entry.rank = idx
        ranked.append(entry)
    return ranked


@router.get(
    "/tiers",
    response_model=list[TierConfigOut],
    summary="Danh sách mốc điểm & danh hiệu Công dân số",
)
async def get_reward_tiers(
    db: AsyncSession = Depends(get_db),
) -> list[TierConfigOut]:
    tiers = await _load_tiers(db)
    return [TierConfigOut(**t) for t in tiers]


@router.get(
    "/catalog",
    response_model=list[RewardCatalogItemOut],
    summary="Danh mục phần thưởng & voucher công dân số Đà Nẵng",
)
async def get_reward_catalog(
    db: AsyncSession = Depends(get_db),
) -> list[RewardCatalogItemOut]:
    items = await _load_catalog(db, active_only=True)
    return [RewardCatalogItemOut.model_validate(item) for item in items]


@router.get(
    "/leaderboard",
    response_model=LeaderboardOut,
    summary="Bảng xếp hạng tuyên dương Công dân số Đà Nẵng (tuân thủ NĐ13)",
)
async def get_leaderboard(
    period: Literal["month", "quarter", "all"] = Query("all", description="Khoảng thời gian xếp hạng"),
    district: str | None = Query(None, description="Lọc theo quận/huyện tại Đà Nẵng"),
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
) -> LeaderboardOut:
    tiers = await _load_tiers(db)
    ranked = await _compute_ranked_entries(
        db=db,
        period=period,
        district=district,
        current_user=current_user,
        tiers=tiers,
    )
    current_entry = next((e for e in ranked if e.is_current_user), None)
    return LeaderboardOut(
        period=period,
        district=district.strip() if district and district.strip() else None,
        total_contributors=len(ranked),
        items=ranked[:limit],
        current_user_entry=current_entry,
    )


@router.get(
    "/me",
    response_model=MyRewardsSummaryOut,
    summary="Xem điểm vinh danh, điểm khả dụng, danh hiệu và ví quà cá nhân",
)
async def get_my_rewards(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MyRewardsSummaryOut:
    tiers = await _load_tiers(db)
    inc_stmt = (
        select(Incident)
        .options(selectinload(Incident.history))
        .where(Incident.citizen_id == current_user.id)
    )
    user_incidents = list((await db.execute(inc_stmt)).scalars().all())

    red_stmt = (
        select(RewardRedemption)
        .where(RewardRedemption.user_id == current_user.id)
        .order_by(RewardRedemption.created_at.desc())
    )
    redemptions = list((await db.execute(red_stmt)).scalars().all())
    total_redeemed = sum(r.points_cost for r in redemptions)

    summary = aggregate_citizen_points(
        user_incidents, total_redeemed_points=total_redeemed, tiers=tiers
    )

    ranked = await _compute_ranked_entries(
        db=db, period="all", current_user=current_user, tiers=tiers
    )
    my_rank = next((e.rank for e in ranked if e.user_id == current_user.id), None)
    now = datetime.now(timezone.utc)

    return MyRewardsSummaryOut(
        user_id=current_user.id,
        full_name=current_user.full_name,
        lifetime_points=summary["lifetime_points"],
        available_points=summary["available_points"],
        total_redeemed_points=summary["total_redeemed_points"],
        verified_reports=summary["verified_reports"],
        rejected_reports=summary["rejected_reports"],
        accuracy_rate=summary["accuracy_rate"],
        rank=my_rank,
        tier=CitizenTierOut(**summary["tier"]),
        ledger=[PointLedgerItemOut(**row) for row in summary["ledger"][:20]],
        redemptions=[
            _serialize_redemption(r, citizen_name=current_user.full_name, now=now)
            for r in redemptions
        ],
    )


@router.post(
    "/redeem",
    response_model=RewardRedemptionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Đổi điểm khả dụng lấy phần thưởng / voucher / giấy chứng nhận",
)
async def redeem_reward(
    body: RewardRedeemIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["CITIZEN"])),
) -> RewardRedemptionOut:
    code = body.reward_code.strip().upper()

    # Lock user row inside transaction to prevent concurrent double-spend of reward points
    await db.execute(
        select(User.id).where(User.id == current_user.id).with_for_update()
    )

    db_item = (
        await db.execute(select(RewardCatalogItem).where(RewardCatalogItem.code == code))
    ).scalar_one_or_none()

    fallback_item = REWARD_CATALOG_BY_CODE.get(code) if db_item is None else None
    if db_item is not None:
        if not db_item.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Phần thưởng này hiện đang tạm ngưng đổi.",
            )
        if db_item.stock_quantity is not None and db_item.stock_quantity <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Phần thưởng '{db_item.name}' đã hết suất.",
            )
        item_code = db_item.code
        item_name = db_item.name
        item_cost = db_item.points_cost
        item_partner = db_item.partner_name
        item_image = db_item.image_url
        item_usage = db_item.usage_instructions
        item_valid_days = db_item.valid_days
    elif fallback_item is not None:
        item_code = fallback_item["code"]
        item_name = fallback_item["name"]
        item_cost = fallback_item["points_cost"]
        item_partner = fallback_item["partner_name"]
        item_image = fallback_item["image_url"]
        item_usage = fallback_item["usage_instructions"]
        item_valid_days = fallback_item["valid_days"]
    else:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy phần thưởng có mã '{code}'.",
        )

    inc_stmt = (
        select(Incident)
        .options(selectinload(Incident.history))
        .where(Incident.citizen_id == current_user.id)
    )
    user_incidents = list((await db.execute(inc_stmt)).scalars().all())

    redeemed_sum_res = await db.execute(
        select(func.coalesce(func.sum(RewardRedemption.points_cost), 0)).where(
            RewardRedemption.user_id == current_user.id
        )
    )
    total_redeemed = int(redeemed_sum_res.scalar() or 0)

    summary = aggregate_citizen_points(user_incidents, total_redeemed_points=total_redeemed)
    if summary["available_points"] < item_cost:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Điểm khả dụng hiện tại ({summary['available_points']} điểm) chưa đủ để đổi "
                f"'{item_name}' (cần {item_cost} điểm)."
            ),
        )

    if db_item is not None and db_item.stock_quantity is not None:
        db_item.stock_quantity -= 1

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=item_valid_days) if item_valid_days and item_valid_days > 0 else None

    voucher = generate_voucher_code()
    redemption = RewardRedemption(
        user_id=current_user.id,
        reward_code=item_code,
        reward_name=item_name,
        points_cost=item_cost,
        voucher_code=voucher,
        status="ISSUED",
        partner_name=item_partner or None,
        image_url=item_image,
        usage_instructions=item_usage,
        expires_at=expires_at,
    )
    db.add(redemption)
    await db.commit()
    await db.refresh(redemption)
    return _serialize_redemption(redemption, citizen_name=current_user.full_name, now=now)


@router.post(
    "/redemptions/{redemption_id}/use",
    response_model=RewardRedemptionOut,
    summary="Công dân tự xác nhận đã sử dụng voucher tại quầy đối tác",
)
async def use_my_voucher(
    redemption_id: UUID,
    body: RedemptionUseIn | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["CITIZEN"])),
) -> RewardRedemptionOut:
    redemption = (
        await db.execute(
            select(RewardRedemption).where(
                RewardRedemption.id == redemption_id,
                RewardRedemption.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()

    if not redemption:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy mã phần thưởng trong ví của bạn.",
        )

    now = datetime.now(timezone.utc)
    eff_status = _effective_status(redemption, now=now)
    if eff_status == "USED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mã phần thưởng này đã được sử dụng trước đó.",
        )
    if eff_status == "EXPIRED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mã phần thưởng này đã hết hạn sử dụng.",
        )

    redemption.status = "USED"
    redemption.used_at = now
    redemption.used_note = (body.note.strip() if body and body.note else None) or "Công dân tự xác nhận sử dụng tại quầy"
    await db.commit()
    await db.refresh(redemption)
    return _serialize_redemption(redemption, citizen_name=current_user.full_name, now=now)


# ---------------------------------------------------------------------------
# Admin Rewards Management & Voucher Verification Counter
# ---------------------------------------------------------------------------


@router.get(
    "/admin/catalog",
    response_model=list[RewardCatalogItemOut],
    summary="[Admin] Xem toàn bộ danh mục phần thưởng (bao gồm đã ẩn)",
)
async def admin_list_catalog(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(["ADMIN"])),
) -> list[RewardCatalogItemOut]:
    items = await _load_catalog(db, active_only=False)
    return [RewardCatalogItemOut.model_validate(item) for item in items]


@router.post(
    "/admin/catalog",
    response_model=RewardCatalogItemOut,
    status_code=status.HTTP_201_CREATED,
    summary="[Admin] Thêm phần thưởng mới",
)
async def admin_create_catalog_item(
    body: RewardCatalogCreateIn,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(["ADMIN"])),
) -> RewardCatalogItemOut:
    norm_code = body.code.strip().upper().replace(" ", "_")
    existing = (
        await db.execute(select(RewardCatalogItem).where(RewardCatalogItem.code == norm_code))
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Mã phần thưởng '{norm_code}' đã tồn tại.",
        )

    item = RewardCatalogItem(
        code=norm_code,
        name=body.name.strip(),
        description=body.description.strip(),
        partner_name=body.partner_name.strip(),
        points_cost=body.points_cost,
        category=body.category,
        image_url=body.image_url.strip() if body.image_url and body.image_url.strip() else None,
        usage_instructions=(
            body.usage_instructions.strip()
            if body.usage_instructions and body.usage_instructions.strip()
            else None
        ),
        stock_quantity=body.stock_quantity,
        valid_days=body.valid_days,
        is_printable_certificate=body.is_printable_certificate,
        is_active=body.is_active,
        sort_order=body.sort_order,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return RewardCatalogItemOut.model_validate(item)


@router.patch(
    "/admin/catalog/{item_id}",
    response_model=RewardCatalogItemOut,
    summary="[Admin] Cập nhật thông tin phần thưởng",
)
async def admin_update_catalog_item(
    item_id: UUID,
    body: RewardCatalogUpdateIn,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(["ADMIN"])),
) -> RewardCatalogItemOut:
    item = (
        await db.execute(select(RewardCatalogItem).where(RewardCatalogItem.id == item_id))
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy phần thưởng cần cập nhật.",
        )

    payload = body.model_dump(exclude_unset=True)
    for field, value in payload.items():
        if isinstance(value, str):
            value = value.strip()
            if field in ("image_url", "usage_instructions") and value == "":
                value = None
        setattr(item, field, value)

    await db.commit()
    await db.refresh(item)
    return RewardCatalogItemOut.model_validate(item)


@router.delete(
    "/admin/catalog/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="[Admin] Xóa phần thưởng khỏi danh mục",
)
async def admin_delete_catalog_item(
    item_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(["ADMIN"])),
) -> None:
    item = (
        await db.execute(select(RewardCatalogItem).where(RewardCatalogItem.id == item_id))
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy phần thưởng cần xóa.",
        )
    await db.delete(item)
    await db.commit()


@router.post(
    "/admin/upload-image",
    summary="[Admin] Tải ảnh minh họa phần thưởng lên máy chủ",
)
async def admin_upload_reward_image(
    file: UploadFile = File(...),
    _: User = Depends(require_roles(["ADMIN"])),
) -> dict[str, str]:
    ext = _ALLOWED_IMAGE_TYPES.get((file.content_type or "").lower())
    if not ext:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chỉ hỗ trợ định dạng ảnh JPG, PNG hoặc WEBP.",
        )

    raw = await file.read()
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tệp ảnh rỗng.",
        )
    if len(raw) > _MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Kích thước ảnh tối đa là 5 MB.",
        )

    rewards_dir = os.path.join(settings.UPLOAD_DIR, "public", "rewards")
    os.makedirs(rewards_dir, exist_ok=True)
    filename = f"{uuid4().hex}{ext}"
    file_path = os.path.join(rewards_dir, filename)
    with open(file_path, "wb") as fp:
        fp.write(raw)

    return {"image_url": f"/uploads/public/rewards/{filename}"}


@router.put(
    "/admin/tiers",
    response_model=list[TierConfigOut],
    summary="[Admin] Cập nhật cấu hình mốc điểm & danh hiệu Công dân số",
)
async def admin_update_tiers(
    body: TiersUpdateIn,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(["ADMIN"])),
) -> list[TierConfigOut]:
    seen_codes: set[str] = set()
    has_zero = False
    normalized: list[dict[str, object]] = []

    for idx, t in enumerate(body.tiers, start=1):
        code = t.code.strip().upper().replace(" ", "_")
        if code in seen_codes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Mã danh hiệu '{code}' bị trùng lặp.",
            )
        seen_codes.add(code)
        if t.min_points == 0:
            has_zero = True
        normalized.append(
            {
                "code": code,
                "name": t.name.strip(),
                "min_points": t.min_points,
                "badge_color": t.badge_color.strip() or "#111111",
                "perks": t.perks.strip() if t.perks and t.perks.strip() else None,
                "sort_order": t.sort_order or idx,
            }
        )

    if not has_zero:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Phải có ít nhất một danh hiệu bắt đầu từ 0 điểm.",
        )

    existing_rows = list((await db.execute(select(CitizenRewardTier))).scalars().all())
    existing_by_code = {r.code: r for r in existing_rows}

    kept_codes = set()
    for data in normalized:
        code = str(data["code"])
        kept_codes.add(code)
        cur = existing_by_code.get(code)
        if cur is not None:
            cur.name = str(data["name"])
            cur.min_points = int(data["min_points"])
            cur.badge_color = str(data["badge_color"])
            cur.perks = str(data["perks"]) if data["perks"] is not None else None
            cur.sort_order = int(data["sort_order"])
        else:
            db.add(
                CitizenRewardTier(
                    code=code,
                    name=str(data["name"]),
                    min_points=int(data["min_points"]),
                    badge_color=str(data["badge_color"]),
                    perks=str(data["perks"]) if data["perks"] is not None else None,
                    sort_order=int(data["sort_order"]),
                )
            )

    removed_ids = [r.id for r in existing_rows if r.code not in kept_codes]
    if removed_ids:
        await db.execute(delete(CitizenRewardTier).where(CitizenRewardTier.id.in_(removed_ids)))

    await db.commit()
    refreshed = await _load_tiers(db)
    return [TierConfigOut(**t) for t in refreshed]


@router.get(
    "/admin/redemptions",
    response_model=list[RewardRedemptionOut],
    summary="[Admin] Danh sách toàn bộ mã phần thưởng đã đổi",
)
async def admin_list_redemptions(
    status_filter: str | None = Query(None, alias="status"),
    search: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(["ADMIN"])),
) -> list[RewardRedemptionOut]:
    stmt = select(RewardRedemption).order_by(RewardRedemption.created_at.desc())
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            RewardRedemption.voucher_code.ilike(q)
            | RewardRedemption.reward_name.ilike(q)
        )
    stmt = stmt.limit(limit)
    rows = list((await db.execute(stmt)).scalars().all())
    if not rows:
        return []

    user_ids = list({r.user_id for r in rows})
    users = list((await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all())
    names_by_id = {u.id: u.full_name for u in users}
    now = datetime.now(timezone.utc)

    serialized = [
        _serialize_redemption(r, citizen_name=names_by_id.get(r.user_id), now=now)
        for r in rows
    ]
    if status_filter and status_filter.strip() and status_filter.strip().upper() != "ALL":
        target = status_filter.strip().upper()
        serialized = [s for s in serialized if s.status == target]
    return serialized


@router.get(
    "/admin/redemptions/lookup",
    response_model=RewardRedemptionOut,
    summary="[Admin] Tra cứu nhanh một mã voucher tại quầy",
)
async def admin_lookup_redemption(
    voucher_code: str = Query(..., min_length=4, max_length=64),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(["ADMIN"])),
) -> RewardRedemptionOut:
    code = voucher_code.strip().upper()
    redemption = (
        await db.execute(
            select(RewardRedemption).where(func.upper(RewardRedemption.voucher_code) == code)
        )
    ).scalar_one_or_none()
    if not redemption:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy mã voucher '{code}'.",
        )
    citizen = (
        await db.execute(select(User).where(User.id == redemption.user_id))
    ).scalar_one_or_none()
    return _serialize_redemption(
        redemption, citizen_name=citizen.full_name if citizen else None
    )


@router.post(
    "/admin/redemptions/{redemption_id}/verify-use",
    response_model=RewardRedemptionOut,
    summary="[Admin] Xác nhận đã trao quà / sử dụng mã voucher tại quầy",
)
async def admin_verify_use_redemption(
    redemption_id: UUID,
    body: RedemptionUseIn | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_roles(["ADMIN"])),
) -> RewardRedemptionOut:
    redemption = (
        await db.execute(
            select(RewardRedemption).where(RewardRedemption.id == redemption_id)
        )
    ).scalar_one_or_none()
    if not redemption:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy mã phần thưởng cần xác thực.",
        )

    now = datetime.now(timezone.utc)
    eff_status = _effective_status(redemption, now=now)
    if eff_status == "USED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mã phần thưởng này đã được xác nhận sử dụng trước đó.",
        )
    if eff_status == "EXPIRED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mã phần thưởng này đã hết hạn sử dụng.",
        )

    redemption.status = "USED"
    redemption.used_at = now
    redemption.verified_by_id = current_user.id
    redemption.used_note = (
        (body.note.strip() if body and body.note else None)
        or f"Đã đối soát bởi {current_user.full_name}"
    )
    await db.commit()
    await db.refresh(redemption)

    citizen = (
        await db.execute(select(User).where(User.id == redemption.user_id))
    ).scalar_one_or_none()
    return _serialize_redemption(
        redemption, citizen_name=citizen.full_name if citizen else None, now=now
    )
