"""Typed Shopify Admin GraphQL capability contracts."""

from pydantic import BaseModel, Field, model_validator


class ShopifyDraftOrderLineItem(BaseModel):
    variant_id: str | None = None
    title: str | None = Field(default=None, max_length=255)
    quantity: int = Field(gt=0)
    unit_price: str | None = Field(default=None, pattern=r"^\d+(\.\d{1,2})?$")

    @model_validator(mode="after")
    def _identifies_product_or_title(self) -> "ShopifyDraftOrderLineItem":
        if not self.variant_id and not self.title:
            raise ValueError("draft order line item requires variant_id or title")
        return self


class CreateDraftOrderIn(BaseModel):
    email: str | None = Field(default=None, max_length=320)
    line_items: list[ShopifyDraftOrderLineItem] = Field(min_length=1)
    note: str | None = Field(default=None, max_length=5_000)
    tags: list[str] = Field(default_factory=list)


class CreateDraftOrderOut(BaseModel):
    draft_order_id: str
    name: str | None = None
    invoice_url: str | None = None


class ListOrdersIn(BaseModel):
    first: int = Field(default=20, ge=1, le=100)
    query: str | None = Field(default=None, max_length=1_000)


class ShopifyOrderSummary(BaseModel):
    order_id: str
    name: str
    display_financial_status: str | None = None
    total_price: str | None = None
    currency_code: str | None = None


class ListOrdersOut(BaseModel):
    orders: list[ShopifyOrderSummary]


class GetOrderIn(BaseModel):
    """Shopify GraphQL global order ID, for example ``gid://shopify/Order/123``."""

    order_id: str = Field(min_length=1, max_length=512)


class GetOrderOut(ShopifyOrderSummary):
    tags: list[str] = Field(default_factory=list)


class AddOrderTagsIn(BaseModel):
    order_id: str = Field(min_length=1, max_length=512)
    tags: list[str] = Field(min_length=1, max_length=250)


class AddOrderTagsOut(BaseModel):
    order_id: str
    tags: list[str]
