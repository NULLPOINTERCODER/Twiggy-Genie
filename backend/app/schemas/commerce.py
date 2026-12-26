from __future__ import annotations

from pydantic import BaseModel, Field


class AddCartItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, gt=0, le=100)
    replace_other_restaurant: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=100)


class PreviewOrderRequest(BaseModel):
    explicit_budget: int | None = Field(default=None, gt=0)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=128)
    confirm_high_value: bool = False


class CancelOrderRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
