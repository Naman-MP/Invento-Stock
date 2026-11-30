from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    sku: str
    quantity: Decimal
    unit: str
    created_at: datetime
    updated_at: datetime


class InventoryOperation(BaseModel):
    product_id: str = Field(min_length=1, max_length=64)
    action: Literal["increase", "decrease"]
    quantity: Decimal = Field(gt=0, le=1_000_000, decimal_places=3)


class InventoryBatchRequest(BaseModel):
    request_id: UUID
    operations: list[InventoryOperation] = Field(min_length=1, max_length=100)


class MovementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    product_id: str
    product_name: str
    action: str
    quantity: Decimal
    previous_quantity: Decimal
    new_quantity: Decimal
    timestamp: datetime
    request_id: str


class InventoryBatchResponse(BaseModel):
    request_id: str
    status: Literal["committed", "already_committed"]
    movements: list[MovementResponse]


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    voice: str | None = Field(default=None, min_length=1, max_length=80)
    language_code: str | None = Field(default=None, min_length=2, max_length=16)
