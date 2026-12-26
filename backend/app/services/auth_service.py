from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import SUPPORTED_CITIES, get_settings, normalize_city
from app.guardrails.allergens import normalize_allergen_list
from app.models.profile import UserProfile
from app.models.user import EvaluationToken, User

_hasher = PasswordHasher()


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, Exception):
        return False


def hash_bearer_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(user_id: uuid.UUID) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=settings.jwt_access_token_expire_minutes)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "typ": "access",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> uuid.UUID:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp"]},
        )
        if payload.get("typ") != "access":
            raise AuthError("Invalid token type.")
        return uuid.UUID(str(payload["sub"]))
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Token has expired.") from exc
    except (jwt.InvalidTokenError, ValueError, KeyError) as exc:
        raise AuthError("Invalid authentication token.") from exc


async def signup_user(
    session: AsyncSession,
    email: str,
    password: str,
    city: str,
    diet: str = "veg",
    allergens: list[str] | None = None,
    default_budget: int | None = None,
    address: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> tuple[User, str]:
    clean_email = email.strip().lower()
    existing = await session.execute(select(User).where(User.email == clean_email))
    if existing.scalar_one_or_none() is not None:
        raise AuthError("An account with this email already exists.", status_code=409)

    norm_city = normalize_city(city)
    if not norm_city or norm_city not in SUPPORTED_CITIES:
        raise AuthError(
            f"Unsupported city '{city}'. Supported cities: {', '.join(SUPPORTED_CITIES)}.",
            status_code=422,
        )

    user = User(
        email=clean_email,
        password_hash=hash_password(password),
        is_eval=False,
    )
    profile = UserProfile(
        user=user,
        city=norm_city,
        diet=diet.strip().lower(),
        allergens=normalize_allergen_list(allergens),
        default_budget=default_budget,
        address=address.strip() if address else None,
        latitude=latitude,
        longitude=longitude,
    )
    session.add(user)
    session.add(profile)
    await session.commit()
    await session.refresh(user, attribute_names=["profile"])
    token = create_access_token(user.id)
    return user, token


async def login_user(session: AsyncSession, email: str, password: str) -> tuple[User, str]:
    clean_email = email.strip().lower()
    result = await session.execute(
        select(User).options(selectinload(User.profile)).where(User.email == clean_email)
    )
    user = result.scalar_one_or_none()
    if user is None or not user.password_hash or not verify_password(password, user.password_hash):
        raise AuthError("Invalid email or password.", status_code=401)
    token = create_access_token(user.id)
    return user, token


async def create_eval_user_and_token(
    session: AsyncSession,
    diet: str,
    allergens: list[str],
    city: str,
    budget: int | None = None,
) -> tuple[User, str]:
    """Exact company evaluation token contract: fresh user + profile + CSPRNG token."""
    norm_diet = diet.strip().lower()
    if norm_diet not in {"veg", "jain", "eggetarian", "nonveg"}:
        raise AuthError(
            f"Unsupported diet '{diet}'. Supported: veg, jain, eggetarian, nonveg.",
            status_code=422,
        )
    norm_city = normalize_city(city)
    if not norm_city or norm_city not in SUPPORTED_CITIES:
        raise AuthError(
            f"Unsupported city '{city}'. Supported cities: {', '.join(SUPPORTED_CITIES)}.",
            status_code=422,
        )
    if budget is not None and budget <= 0:
        raise AuthError("Budget must be positive.", status_code=422)

    uid = uuid.uuid4()
    user = User(
        id=uid,
        email=f"eval-{uid.hex}@twiggy.local",
        password_hash=None,
        is_eval=True,
    )
    profile = UserProfile(
        user=user,
        city=norm_city,
        diet=norm_diet,
        allergens=normalize_allergen_list(allergens),
        default_budget=budget,
        address=None,
        latitude=None,
        longitude=None,
    )
    raw_token = f"twg_eval_{secrets.token_urlsafe(32)}"
    token_row = EvaluationToken(
        user=user,
        token_hash=hash_bearer_token(raw_token),
        token_prefix=raw_token[:16],
    )
    session.add(user)
    session.add(profile)
    session.add(token_row)
    await session.commit()
    await session.refresh(user, attribute_names=["profile"])
    return user, raw_token


async def authenticate_bearer_token(session: AsyncSession, raw_token: str) -> User:
    """Resolve either an evaluation opaque bearer token or a standard JWT access token."""
    token = (raw_token or "").strip()
    if not token:
        raise AuthError("Missing bearer token.")

    # Fast path for opaque evaluation tokens
    token_hash = hash_bearer_token(token)
    res = await session.execute(
        select(EvaluationToken)
        .options(selectinload(EvaluationToken.user).selectinload(User.profile))
        .where(EvaluationToken.token_hash == token_hash)
    )
    eval_row = res.scalar_one_or_none()
    if eval_row is not None:
        now = datetime.now(timezone.utc)
        if eval_row.revoked_at is not None:
            raise AuthError("Evaluation token has been revoked.")
        if eval_row.expires_at is not None:
            exp = eval_row.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp <= now:
                raise AuthError("Evaluation token has expired.")
        return eval_row.user

    # Standard JWT session token
    user_id = decode_access_token(token)
    u_res = await session.execute(
        select(User).options(selectinload(User.profile)).where(User.id == user_id)
    )
    user = u_res.scalar_one_or_none()
    if user is None:
        raise AuthError("Authenticated user not found.")
    return user


async def update_user_profile(
    session: AsyncSession,
    user: User,
    *,
    address: str | None = None,
    city: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    diet: str | None = None,
    allergens: list[str] | None = None,
    default_budget: int | None = None,
    clear_budget: bool = False,
) -> UserProfile:
    profile = user.profile
    if profile is None:
        res = await session.execute(select(UserProfile).where(UserProfile.user_id == user.id))
        profile = res.scalar_one()

    if address is not None:
        profile.address = address.strip() or None
    if city is not None:
        norm_city = normalize_city(city)
        if not norm_city or norm_city not in SUPPORTED_CITIES:
            raise AuthError(
                f"Unsupported city '{city}'. Supported cities: {', '.join(SUPPORTED_CITIES)}.",
                status_code=422,
            )
        profile.city = norm_city
    if latitude is not None:
        profile.latitude = latitude
    if longitude is not None:
        profile.longitude = longitude
    if diet is not None:
        norm_diet = diet.strip().lower()
        if norm_diet not in {"veg", "jain", "eggetarian", "nonveg"}:
            raise AuthError(f"Unsupported diet '{diet}'.", status_code=422)
        profile.diet = norm_diet
    if allergens is not None:
        profile.allergens = normalize_allergen_list(allergens)
    if clear_budget:
        profile.default_budget = None
    elif default_budget is not None:
        if default_budget <= 0:
            raise AuthError("Budget must be positive.", status_code=422)
        profile.default_budget = default_budget

    await session.commit()
    await session.refresh(profile)
    return profile
