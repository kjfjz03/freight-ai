from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class InvoiceSchema(BaseModel):
    invoice_number: str | None = None
    cmr_number: str | None = None
    invoice_date: date | None = None

    seller_name: str | None = None
    seller_address: str | None = None
    buyer_name: str | None = None
    buyer_address: str | None = None
    bill_to_name: str | None = None
    bill_to_address: str | None = None
    shipper_name: str | None = None
    shipper_address: str | None = None
    ship_to_name: str | None = None
    ship_to_address: str | None = None

    goods_description: str | None = None
    gross_weight_kg: Decimal | None = Field(default=None, ge=0)
    vehicle_registration: str | None = None
    trailer_registration: str | None = None

    currency: str | None = None
    total_amount: Decimal | None = Field(default=None, ge=0)
