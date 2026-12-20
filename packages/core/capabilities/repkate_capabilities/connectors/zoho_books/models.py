"""Typed Zoho Books action contracts."""

from pydantic import BaseModel, Field


class InvoiceLineItem(BaseModel):
    item_id: str | None = Field(default=None, min_length=1)
    name: str | None = Field(default=None, min_length=1, max_length=500)
    rate: float = Field(ge=0)
    quantity: float = Field(default=1, gt=0)


class CreateInvoiceIn(BaseModel):
    organization_id: str = Field(min_length=1)
    customer_id: str = Field(min_length=1)
    line_items: list[InvoiceLineItem] = Field(min_length=1)
    reference_number: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=4_000)


class CreateInvoiceOut(BaseModel):
    invoice_id: str
    invoice_number: str | None = None
    status: str | None = None
