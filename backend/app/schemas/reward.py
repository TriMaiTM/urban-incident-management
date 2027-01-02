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
    badge_color: str = "#111111"
    perks: str | None = None
    next_tier_name: str | None = None
    next_tier_points: int | None = None


class TierConfigOut(BaseModel):
    id: UUID | None = None
    code: str
    name: str
    min_points: int
    badge_color: str = "#111111"
    perks: str | None = None
    sort_order: int = 0

    model_config = ConfigDict(from_attributes=True)


class TierConfigIn(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    min_points: int = Field(..., ge=0, le=1_000_000)
    badge_color: str = Field(default="#111111", max_length=32)
    perks: str | None = Field(default=None, max_length=255)
    sort_order: int = Field(default=0, ge=0)


class TiersUpdateIn(BaseModel):
    tiers: list[TierConfigIn] = Field(..., min_length=1)


class RewardCatalogItemOut(BaseModel):
    id: UUID | None = None
    code: str
    name: str
    description: str
    partner_name: str = ""
    points_cost: int
    category: str
    image_url: str | None = None
    usage_instructions: str | None = None
    stock_quantity: int | None = None
    valid_days: int = 60
    is_printable_certificate: bool = False
    is_active: bool = True
    sort_order: int = 0

    model_config = ConfigDict(from_attributes=True)


class RewardCatalogCreateIn(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=255)
    description: str = Field(default="", max_length=2000)
    partner_name: str = Field(default="", max_length=255)
    points_cost: int = Field(..., ge=1, le=1_000_000)
    category: Literal["VOUCHER", "GIFT", "CERTIFICATE"] = "VOUCHER"
    image_url: str | None = Field(default=None, max_length=512)
    usage_instructions: str | None = Field(default=None, max_length=4000)
    stock_quantity: int | None = Field(default=None, ge=0)
    valid_days: int = Field(default=60, ge=0, le=3650)
    is_printable_certificate: bool = False
    is_active: bool = True
    sort_order: int = Field(default=0, ge=0)


class RewardCatalogUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    partner_name: str | None = Field(default=None, max_length=255)
    points_cost: int | None = Field(default=None, ge=1, le=1_000_000)
    category: Literal["VOUCHER", "GIFT", "CERTIFICATE"] | None = None
    image_url: str | None = Field(default=None, max_length=512)
    usage_instructions: str | None = Field(default=None, max_length=4000)
    stock_quantity: int | None = Field(default=None, ge=0)
    valid_days: int | None = Field(default=None, ge=0, le=3650)
    is_printable_certificate: bool | None = None
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0)


class RewardRedeemIn(BaseModel):
    reward_code: str = Field(..., min_length=2, max_length=64)


class RedemptionUseIn(BaseModel):
    note: str | None = Field(default=None, max_length=255)


class RewardRedemptionOut(BaseModel):
    id: UUID
    user_id: UUID
    reward_code: str
    reward_name: str
    points_cost: int
    voucher_code: str
    status: str
    partner_name: str | None = None
    image_url: str | None = None
    usage_instructions: str | None = None
    expires_at: datetime | None = None
    used_at: datetime | None = None
    used_note: str | None = None
    citizen_name: str | None = None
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
    badge_color: str = "#111111"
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
