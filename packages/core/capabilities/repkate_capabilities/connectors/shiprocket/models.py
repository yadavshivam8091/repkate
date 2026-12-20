"""Typed Shiprocket order contracts."""

from pydantic import BaseModel, Field


class ShiprocketOrderItem(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    sku: str = Field(min_length=1, max_length=128)
    units: int = Field(gt=0)
    selling_price: float = Field(gt=0)
    discount: float = Field(default=0, ge=0)
    tax: float = Field(default=0, ge=0)
    hsn: str | None = Field(default=None, max_length=32)


class CreateOrderIn(BaseModel):
    order_id: str = Field(min_length=1, max_length=128)
    order_date: str = Field(min_length=10, max_length=64)
    pickup_location: str = Field(min_length=1, max_length=255)
    billing_customer_name: str = Field(min_length=1, max_length=255)
    billing_last_name: str | None = Field(default=None, max_length=255)
    billing_address: str = Field(min_length=1, max_length=1_000)
    billing_city: str = Field(min_length=1, max_length=128)
    billing_pincode: str = Field(min_length=3, max_length=16)
    billing_state: str = Field(min_length=1, max_length=128)
    billing_country: str = Field(default="India", min_length=1, max_length=128)
    billing_email: str | None = Field(default=None, max_length=320)
    billing_phone: str = Field(min_length=6, max_length=32)
    order_items: list[ShiprocketOrderItem] = Field(min_length=1)
    payment_method: str = Field(default="Prepaid", min_length=1, max_length=64)
    sub_total: float = Field(gt=0)
    length: float = Field(gt=0)
    breadth: float = Field(gt=0)
    height: float = Field(gt=0)
    weight: float = Field(gt=0)


class CreateOrderOut(BaseModel):
    order_id: int | None = None
    shipment_id: int | None = None
    status: str | None = None
    awb_code: str | None = None


class GetShipmentIn(BaseModel):
    shipment_id: int = Field(gt=0)


class ShipmentDetails(BaseModel):
    shipment_id: int
    status: str | None = None
    awb_code: str | None = None
    courier_name: str | None = None
    etd: str | None = None
    tracking_url: str | None = None


class GetShipmentOut(ShipmentDetails):
    pass


class AssignAwbIn(BaseModel):
    shipment_id: int = Field(gt=0)
    courier_id: int | None = Field(default=None, gt=0)
    reassign: bool = False
    is_return: bool = False


class AssignAwbOut(ShipmentDetails):
    assigned: bool


class CancelShipmentsIn(BaseModel):
    awbs: list[str] = Field(min_length=1, max_length=2_000)


class CancelShipmentsOut(BaseModel):
    requested_awbs: list[str]
    status: str | None = None
    message: str | None = None
