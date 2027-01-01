"""Citizen Rewards & Honor Leaderboard API endpoints."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_current_user_optional, require_roles
from app.core.database import get_db
from app.models.incident import Incident
from app.models.reward import RewardRedemption
from app.models.user import User
from app.schemas.incident import abbreviate_person_name
from app.schemas.reward import (
    CitizenTierOut,
    LeaderboardEntryOut,
    LeaderboardOut,
    MyRewardsSummaryOut,
    PointLedgerItemOut,
    RewardCatalogItemOut,
    RewardRedeemIn,
    RewardRedemptionOut,
)
from app.services.rewards import (
    REWARD_CATALOG,
    REWARD_CATALOG_BY_CODE,
    aggregate_citizen_points,
    generate_voucher_code,
)

router = APIRouter(prefix="/rewards", tags=["Citizen Rewards & Leaderboard"])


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


async def _compute_ranked_entries(
    db: AsyncSession,
    period: Literal["month", "quarter", "all"] = "all",
    district: str | None = None,
    current_user: User | None = None,
) -> list[LeaderboardEntryOut]:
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

        summary = aggregate_citizen_points(user_incidents, total_redeemed_points=0)
        if summary["verified_reports"] == 0 and summary["lifetime_points"] == 0:
            continue

        districts = [inc.district.strip() for inc in user_incidents if inc.district and inc.district.strip()]
        top_district = Counter(districts).most_common(1)[0][0] if districts else None

        is_me = current_user is not None and current_user.id == uid
        entry = LeaderboardEntryOut(
            rank=0,
            user_id=uid,
            display_name=_format_display_name(user_obj.full_name, is_self=is_me),
            tier_code=summary["tier"]["code"],
            tier_name=summary["tier"]["name"],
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
    "/catalog",
    response_model=list[RewardCatalogItemOut],
    summary="Danh mục phần thưởng & voucher công dân số Đà Nẵng",
)
async def get_reward_catalog() -> list[RewardCatalogItemOut]:
    return [RewardCatalogItemOut(**item) for item in REWARD_CATALOG]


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
    ranked = await _compute_ranked_entries(
        db=db,
        period=period,
        district=district,
        current_user=current_user,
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
    summary="Xem điểm vinh danh, điểm khả dụng, danh hiệu và lịch sử đổi thưởng cá nhân",
)
async def get_my_rewards(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MyRewardsSummaryOut:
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

    summary = aggregate_citizen_points(user_incidents, total_redeemed_points=total_redeemed)

    ranked = await _compute_ranked_entries(db=db, period="all", current_user=current_user)
    my_rank = next((e.rank for e in ranked if e.user_id == current_user.id), None)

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
        redemptions=[RewardRedemptionOut.model_validate(r) for r in redemptions],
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
    reward_item = REWARD_CATALOG_BY_CODE.get(code)
    if not reward_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy phần thưởng có mã '{code}'.",
        )

    # Lock user row inside transaction to prevent concurrent double-spend of reward points
    await db.execute(
        select(User.id).where(User.id == current_user.id).with_for_update()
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
    if summary["available_points"] < reward_item["points_cost"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Điểm khả dụng hiện tại ({summary['available_points']} điểm) chưa đủ để đổi "
                f"'{reward_item['name']}' (cần {reward_item['points_cost']} điểm)."
            ),
        )

    voucher = generate_voucher_code()
    redemption = RewardRedemption(
        user_id=current_user.id,
        reward_code=reward_item["code"],
        reward_name=reward_item["name"],
        points_cost=reward_item["points_cost"],
        voucher_code=voucher,
        status="ISSUED",
    )
    db.add(redemption)
    await db.commit()
    await db.refresh(redemption)
    return RewardRedemptionOut.model_validate(redemption)
