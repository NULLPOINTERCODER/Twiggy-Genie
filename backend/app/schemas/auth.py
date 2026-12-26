from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, EmailStr, Field

DietType = Literal["veg", "nonveg", "jain", "eggetarian"]


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    city: str
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int | None = Field(default=None, gt=0)
    address: str | None = Field(default=None, max_length=500)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    address: str | None = Field(default=None, max_length=500)
    city: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    diet: DietType | None = None
    allergens: list[str] | None = None
    default_budget: int | None = Field(default=None, gt=0)
    clear_budget: bool = False


class ProfileResponse(BaseModel):
    address: str | None = None
    city: str
    latitude: float | None = None
    longitude: float | None = None
    diet: DietType
    allergens: list[str]
    default_budget: int | None = None


class UserResponse(BaseModel):
    id: str
    email: str
    is_eval: bool
    profile: ProfileResponse


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class EvalTokenRequest(BaseModel):
    """Exact company evaluation token contract."""

    diet: DietType
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int | None = Field(default=None, gt=0)


class EvalTokenResponse(BaseModel):
    """Exact company evaluation token response: only {"token": "..."}."""

    token: str
