"""Typed Amazon Selling Partner API order and report contracts."""

from pydantic import BaseModel, Field, model_validator


class ListOrdersIn(BaseModel):
    marketplace_ids: list[str] = Field(min_length=1)
    created_after: str = Field(min_length=20, max_length=64)
    created_before: str | None = Field(default=None, min_length=20, max_length=64)
    max_results_per_page: int = Field(default=20, ge=1, le=100)


class AmazonOrderSummary(BaseModel):
    amazon_order_id: str
    order_status: str | None = None
    purchase_date: str | None = None
    order_total_amount: str | None = None
    order_total_currency: str | None = None


class ListOrdersOut(BaseModel):
    orders: list[AmazonOrderSummary]
    next_token: str | None = None


class GetOrderIn(BaseModel):
    amazon_order_id: str = Field(min_length=1, max_length=128)


class GetOrderOut(AmazonOrderSummary):
    sales_channel: str | None = None
    fulfillment_channel: str | None = None


class CreateReportIn(BaseModel):
    """Request an Amazon report; report type is intentionally caller-selected."""

    report_type: str = Field(min_length=1, max_length=256)
    marketplace_ids: list[str] = Field(min_length=1, max_length=50)
    data_start_time: str | None = Field(default=None, min_length=20, max_length=64)
    data_end_time: str | None = Field(default=None, min_length=20, max_length=64)
    report_options: dict[str, str] | None = None

    @model_validator(mode="after")
    def _valid_time_window(self) -> "CreateReportIn":
        if (
            self.data_start_time is not None
            and self.data_end_time is not None
            and self.data_start_time > self.data_end_time
        ):
            raise ValueError("data_start_time must be earlier than or equal to data_end_time")
        return self


class CreateReportOut(BaseModel):
    report_id: str


class GetReportIn(BaseModel):
    report_id: str = Field(min_length=1, max_length=256)


class GetReportOut(BaseModel):
    report_id: str
    report_type: str | None = None
    processing_status: str | None = None
    report_document_id: str | None = None
    created_time: str | None = None
    data_start_time: str | None = None
    data_end_time: str | None = None
