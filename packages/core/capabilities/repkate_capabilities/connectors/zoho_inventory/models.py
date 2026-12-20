"""Typed Zoho Inventory action contracts."""

from pydantic import BaseModel, Field


class SalesOrderLineItem(BaseModel):
    item_id: str = Field(min_length=1)
    quantity: float = Field(gt=0)
    rate: float | None = Field(default=None, ge=0)


class CreateSalesOrderIn(BaseModel):
    organization_id: str = Field(min_length=1)
    customer_id: str = Field(min_length=1)
    line_items: list[SalesOrderLineItem] = Field(min_length=1)
    reference_number: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=4_000)


class CreateSalesOrderOut(BaseModel):
    salesorder_id: str
    salesorder_number: str | None = None
    status: str | None = None
