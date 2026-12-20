"""Typed Razorpay capability inputs and outputs."""

from pydantic import BaseModel, Field


class PaymentLinkCustomer(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    contact: str | None = Field(default=None, max_length=20)


class PaymentLinkNotify(BaseModel):
    sms: bool = False
    email: bool = False


class CreatePaymentLinkIn(BaseModel):
    amount: int = Field(gt=0, description="Amount in the smallest currency unit (paise for INR).")
    reference_id: str = Field(min_length=1, max_length=40)
    currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    description: str | None = Field(default=None, max_length=2048)
    customer: PaymentLinkCustomer | None = None
    notify: PaymentLinkNotify = Field(default_factory=PaymentLinkNotify)
    reminder_enable: bool = False
    expire_by: int | None = Field(default=None, gt=0)
    notes: dict[str, str] = Field(default_factory=dict, max_length=15)


class GetPaymentLinkIn(BaseModel):
    payment_link_id: str = Field(pattern=r"^plink_[A-Za-z0-9]+$")


class PaymentLinkOut(BaseModel):
    id: str
    short_url: str
    status: str
    amount: int
    amount_paid: int = 0
    currency: str
    reference_id: str
