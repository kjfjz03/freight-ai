
from datetime import date
from decimal import Decimal
from pydantic import BaseModel, Field


class CMRSchema(BaseModel):

    cmr_number: str | None = None

    sender_name: str | None = None
    sender_address: str | None = None

    consignee_name: str | None = None
    consignee_address: str | None = None

    carrier_name: str | None = None
    carrier_address: str | None = None

    loading_place: str | None = None
    loading_date: date | None = None

    delivery_place: str | None = None
    delivery_date: date | None = None

    goods_description: str | None = None

    number_of_packages: int | None = Field(
        default=None,
        ge=0
    )

    gross_weight_kg: Decimal | None = Field(
        default=None,
        ge=0
    )

    vehicle_registration: str | None = None
    trailer_registration: str | None = None

    special_instructions: str | None = None
