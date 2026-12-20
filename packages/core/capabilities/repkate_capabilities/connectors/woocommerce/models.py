"""Typed WooCommerce REST capability contracts."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class WooCommerceAddress(BaseModel):
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=32)
    address_1: str | None = Field(default=None, max_length=255)
    address_2: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=128)
    state: str | None = Field(default=None, max_length=128)
    postcode: str | None = Field(default=None, max_length=32)
    country: str | None = Field(default=None, min_length=2, max_length=2)


class WooCommerceOrderLineItem(BaseModel):
    product_id: int = Field(gt=0)
    variation_id: int | None = Field(default=None, gt=0)
    quantity: int = Field(gt=0)


class CreateOrderIn(BaseModel):
    line_items: list[WooCommerceOrderLineItem] = Field(min_length=1)
    billing: WooCommerceAddress | None = None
    shipping: WooCommerceAddress | None = None
    customer_id: int | None = Field(default=None, gt=0)
    payment_method: str | None = Field(default=None, max_length=128)
    payment_method_title: str | None = Field(default=None, max_length=255)
    set_paid: bool = False
    customer_note: str | None = Field(default=None, max_length=5_000)


class CreateOrderOut(BaseModel):
    order_id: int
    number: str
    status: str
    total: str | None = None
    currency: str | None = None


class WooCommerceOrder(BaseModel):
    order_id: int
    number: str
    status: str
    total: str | None = None
    currency: str | None = None
    date_created: str | None = None
    customer_id: int | None = None


class GetOrderIn(BaseModel):
    order_id: int = Field(gt=0)


class GetOrderOut(WooCommerceOrder):
    pass


class ListOrdersIn(BaseModel):
    status: str | None = Field(default=None, min_length=1, max_length=64)
    after: str | None = Field(default=None, min_length=20, max_length=64)
    before: str | None = Field(default=None, min_length=20, max_length=64)
    per_page: int = Field(default=20, ge=1, le=100)
    page: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def _valid_window(self) -> "ListOrdersIn":
        if self.after is not None and self.before is not None and self.after >= self.before:
            raise ValueError("after must be earlier than before")
        return self


class ListOrdersOut(BaseModel):
    orders: list[WooCommerceOrder]


class UpdateOrderStatusIn(BaseModel):
    order_id: int = Field(gt=0)
    status: Literal[
        "pending", "processing", "on-hold", "completed", "cancelled", "refunded", "failed"
    ]


class UpdateOrderStatusOut(WooCommerceOrder):
    pass
