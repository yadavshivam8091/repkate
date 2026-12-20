"""Typed Cashfree Payment Gateway action contracts."""

from pydantic import BaseModel, Field


class CashfreeCustomerDetails(BaseModel):
    customer_id: str = Field(min_length=1, max_length=50)
    customer_phone: str = Field(min_length=6, max_length=32)
    customer_email: str | None = Field(default=None, max_length=320)
    customer_name: str | None = Field(default=None, max_length=255)


class CreateOrderIn(BaseModel):
    order_id: str = Field(min_length=3, max_length=45, pattern=r"^[A-Za-z0-9_-]+$")
    order_amount: float = Field(gt=0)
    customer_details: CashfreeCustomerDetails
    order_currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    order_note: str | None = Field(default=None, max_length=180)
    order_meta: dict[str, str] = Field(default_factory=dict)


class CreateOrderOut(BaseModel):
    cf_order_id: str
    order_id: str
    payment_session_id: str | None = None
    order_status: str | None = None
