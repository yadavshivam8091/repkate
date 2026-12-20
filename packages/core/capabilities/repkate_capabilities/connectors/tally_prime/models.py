"""Typed, accounting-safe TallyPrime voucher contracts."""

from decimal import Decimal

from pydantic import BaseModel, Field


class TallyVoucherLine(BaseModel):
    ledger_name: str = Field(min_length=1, max_length=255)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    is_deemed_positive: bool


class CreateSalesVoucherIn(BaseModel):
    company_name: str = Field(min_length=1, max_length=255)
    voucher_number: str = Field(min_length=1, max_length=128)
    voucher_date: str = Field(min_length=10, max_length=32)
    party_ledger_name: str = Field(min_length=1, max_length=255)
    narration: str | None = Field(default=None, max_length=2_000)
    lines: list[TallyVoucherLine] = Field(min_length=2)


class CreateSalesVoucherOut(BaseModel):
    voucher_number: str
    master_id: str | None = None
    altered: bool = False
