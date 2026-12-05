"""Pydantic v2 schemas for Citizen Rewards & Honor Leaderboard."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CitizenTierOut(BaseModel):
    code: str
    name: str
    min_points: int
    next_tier_name: str | None = None
    next_tier_points: int | None = None


class RewardCatalogItemOut(BaseModel):
    code: str
    name: str
    description: str
    points_cost: int
    category: str
    is_printable_certificate: bool = False


class RewardRedeemIn(BaseModel):
    reward_code: str = Field(..., min_length=2, max_length=64)


class RewardRedemptionOut(BaseModel):
    id: UUID
    user_id: UUID
    reward_code: str
    reward_name: str
    points_cost: int
    voucher_code: str
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PointLedgerItemOut(BaseModel):
    ticket_code: str
    title: str
    status: str
    points: int
    reasons: list[str]
    created_at: str | None = None


class MyRewardsSummaryOut(BaseModel):
    user_id: UUID
    full_name: str
    lifetime_points: int
    available_points: int
    total_redeemed_points: int
    verified_reports: int
    rejected_reports: int
    accuracy_rate: float
    rank: int | None = None
    tier: CitizenTierOut
    ledger: list[PointLedgerItemOut] = Field(default_factory=list)
    redemptions: list[RewardRedemptionOut] = Field(default_factory=list)


class LeaderboardEntryOut(BaseModel):
    rank: int
    user_id: UUID
    display_name: str
    tier_code: str
    tier_name: str
    verified_reports: int
    rejected_reports: int
    accuracy_rate: float
    lifetime_points: int
    top_district: str | None = None
    is_current_user: bool = False


class LeaderboardOut(BaseModel):
    period: Literal["month", "quarter", "all"]
    district: str | None = None
    total_contributors: int
    items: list[LeaderboardEntryOut]
    current_user_entry: LeaderboardEntryOut | None = None
