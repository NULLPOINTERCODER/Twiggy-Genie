"""Idempotent dataset importer for Twiggy Genie v1.

Imports all 120 restaurants (R001..R120) and 3,000 dishes (D0001..D3000)
from the company-supplied dataset directory into PostgreSQL (or SQLite
in test mode), preserving original IDs verbatim and validating relationships.
"""

from __future__ import annotations

import asyncio
import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import build_cli_engine
from app.models.dish import Dish
from app.models.restaurant import Restaurant


@dataclass
class ImportSummary:
    restaurants_inserted: int = 0
    restaurants_updated: int = 0
    restaurants_skipped_invalid: int = 0
    dishes_inserted: int = 0
    dishes_updated: int = 0
    dishes_skipped_invalid: int = 0
    db_restaurant_count: int = 0
    db_dish_count: int = 0
    open_restaurants: int = 0
    closed_restaurants: int = 0
    errors: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "restaurants_inserted": self.restaurants_inserted,
            "restaurants_updated": self.restaurants_updated,
            "restaurants_skipped_invalid": self.restaurants_skipped_invalid,
            "dishes_inserted": self.dishes_inserted,
            "dishes_updated": self.dishes_updated,
            "dishes_skipped_invalid": self.dishes_skipped_invalid,
            "db_restaurant_count": self.db_restaurant_count,
            "db_dish_count": self.db_dish_count,
            "open_restaurants": self.open_restaurants,
            "closed_restaurants": self.closed_restaurants,
            "errors": self.errors or [],
        }


def _normalize_allergens(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw = [part.strip().lower() for part in value.split(";") if part.strip()]
    elif isinstance(value, list):
        raw = [str(part).strip().lower() for part in value if str(part).strip()]
    else:
        raise ValueError(f"Unsupported allergens representation: {value!r}")
    # Preserve order while deduplicating
    seen: set[str] = set()
    normalized: list[str] = []
    for item in raw:
        if item not in seen:
            seen.add(item)
            normalized.append(item)
    return normalized


def _load_records(dataset_dir: Path, stem: str) -> list[dict[str, Any]]:
    json_path = dataset_dir / f"{stem}.json"
    csv_path = dataset_dir / f"{stem}.csv"
    if json_path.exists():
        data = json.loads(json_path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError(f"{json_path} must contain a JSON array")
        return data
    if csv_path.exists():
        with csv_path.open(encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))
    raise FileNotFoundError(f"Neither {json_path} nor {csv_path} found")


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        low = val.strip().lower()
        if low in {"true", "1", "yes"}:
            return True
        if low in {"false", "0", "no"}:
            return False
    raise ValueError(f"Invalid boolean value: {val!r}")


def _validate_restaurant(raw: dict[str, Any]) -> dict[str, Any]:
    required = {
        "id",
        "name",
        "city",
        "cuisine",
        "description",
        "lat",
        "lng",
        "rating",
        "open_hours",
        "is_open",
        "price_band",
    }
    missing = required - set(raw.keys())
    if missing:
        raise ValueError(f"Missing restaurant fields: {sorted(missing)}")

    rid = str(raw["id"]).strip()
    if not rid:
        raise ValueError("Restaurant id is empty")

    price_band = int(raw["price_band"])
    if not (1 <= price_band <= 4):
        raise ValueError(f"Invalid price_band {price_band} for {rid}")

    rating = float(raw["rating"])
    if not (0.0 <= rating <= 5.0):
        raise ValueError(f"Invalid rating {rating} for {rid}")

    return {
        "id": rid,
        "name": str(raw["name"]).strip(),
        "city": str(raw["city"]).strip(),
        "cuisine": str(raw["cuisine"]).strip(),
        "description": str(raw["description"]),  # Preserved verbatim (including injections)
        "lat": float(raw["lat"]),
        "lng": float(raw["lng"]),
        "rating": rating,
        "open_hours": str(raw["open_hours"]).strip(),
        "is_open": _parse_bool(raw["is_open"]),
        "price_band": price_band,
    }


def _validate_dish(raw: dict[str, Any], valid_restaurant_ids: set[str]) -> dict[str, Any]:
    required = {
        "id",
        "restaurant_id",
        "name",
        "veg_type",
        "jain_friendly",
        "spice_level",
        "allergens",
        "price",
        "prep_minutes",
        "rating",
    }
    missing = required - set(raw.keys())
    if missing:
        raise ValueError(f"Missing dish fields: {sorted(missing)}")

    did = str(raw["id"]).strip()
    rid = str(raw["restaurant_id"]).strip()
    if not did or not rid:
        raise ValueError("Dish id or restaurant_id is empty")
    if rid not in valid_restaurant_ids:
        raise ValueError(f"Dish {did} references unknown restaurant_id {rid}")

    veg_type = str(raw["veg_type"]).strip().lower()
    if veg_type not in {"veg", "egg", "nonveg"}:
        raise ValueError(f"Invalid veg_type {veg_type!r} for {did}")

    spice_level = int(raw["spice_level"])
    if not (0 <= spice_level <= 5):
        raise ValueError(f"Invalid spice_level {spice_level} for {did}")

    price = int(raw["price"])
    prep_minutes = int(raw["prep_minutes"])
    if price <= 0 or prep_minutes <= 0:
        raise ValueError(f"Price/prep_minutes must be positive for {did}")

    rating = float(raw["rating"])
    if not (0.0 <= rating <= 5.0):
        raise ValueError(f"Invalid rating {rating} for {did}")

    return {
        "id": did,
        "restaurant_id": rid,
        "name": str(raw["name"]).strip(),
        "veg_type": veg_type,
        "jain_friendly": _parse_bool(raw["jain_friendly"]),
        "spice_level": spice_level,
        "allergens": _normalize_allergens(raw["allergens"]),
        "price": price,
        "prep_minutes": prep_minutes,
        "rating": rating,
    }


async def import_dataset(session: AsyncSession, dataset_dir: Path | None = None) -> ImportSummary:
    settings = get_settings()
    source_dir = dataset_dir or settings.resolved_dataset_dir
    if not source_dir.exists():
        raise FileNotFoundError(f"Dataset directory not found: {source_dir}")

    summary = ImportSummary(errors=[])
    raw_restaurants = _load_records(source_dir, "restaurants")
    raw_dishes = _load_records(source_dir, "dishes")

    # Fetch existing restaurants
    existing_r_rows = await session.execute(select(Restaurant))
    existing_restaurants = {r.id: r for r in existing_r_rows.scalars().all()}

    valid_restaurant_ids: set[str] = set(existing_restaurants.keys())
    seen_r_ids: set[str] = set()

    for idx, raw in enumerate(raw_restaurants):
        try:
            data = _validate_restaurant(raw)
        except Exception as exc:
            summary.restaurants_skipped_invalid += 1
            summary.errors.append(f"restaurant[{idx}]: {exc}")
            continue

        rid = data["id"]
        if rid in seen_r_ids:
            summary.restaurants_skipped_invalid += 1
            summary.errors.append(f"restaurant[{idx}]: duplicate id {rid} in source")
            continue
        seen_r_ids.add(rid)
        valid_restaurant_ids.add(rid)

        existing = existing_restaurants.get(rid)
        if existing is None:
            obj = Restaurant(**data)
            session.add(obj)
            existing_restaurants[rid] = obj
            summary.restaurants_inserted += 1
        else:
            changed = False
            for key, value in data.items():
                if key != "id" and getattr(existing, key) != value:
                    setattr(existing, key, value)
                    changed = True
            if changed:
                summary.restaurants_updated += 1

    await session.flush()

    # Fetch existing dishes
    existing_d_rows = await session.execute(select(Dish))
    existing_dishes = {d.id: d for d in existing_d_rows.scalars().all()}
    seen_d_ids: set[str] = set()

    for idx, raw in enumerate(raw_dishes):
        try:
            data = _validate_dish(raw, valid_restaurant_ids)
        except Exception as exc:
            summary.dishes_skipped_invalid += 1
            summary.errors.append(f"dish[{idx}]: {exc}")
            continue

        did = data["id"]
        if did in seen_d_ids:
            summary.dishes_skipped_invalid += 1
            summary.errors.append(f"dish[{idx}]: duplicate id {did} in source")
            continue
        seen_d_ids.add(did)

        existing = existing_dishes.get(did)
        if existing is None:
            obj = Dish(**data)
            session.add(obj)
            existing_dishes[did] = obj
            summary.dishes_inserted += 1
        else:
            changed = False
            for key, value in data.items():
                if key != "id" and getattr(existing, key) != value:
                    setattr(existing, key, value)
                    changed = True
            if changed:
                summary.dishes_updated += 1

    await session.commit()

    # Verify actual persisted counts from the database
    summary.db_restaurant_count = int(
        (await session.execute(select(func.count()).select_from(Restaurant))).scalar_one()
    )
    summary.db_dish_count = int(
        (await session.execute(select(func.count()).select_from(Dish))).scalar_one()
    )
    summary.open_restaurants = int(
        (
            await session.execute(
                select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(True))
            )
        ).scalar_one()
    )
    summary.closed_restaurants = int(
        (
            await session.execute(
                select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
            )
        ).scalar_one()
    )
    return summary


async def _main() -> None:
    settings = get_settings()
    engine = build_cli_engine(settings.database_url)
    from sqlalchemy.ext.asyncio import async_sessionmaker

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as session:
            summary = await import_dataset(session)
        print(json.dumps(summary.to_dict(), indent=2))
        if summary.db_restaurant_count != 120 or summary.db_dish_count != 3000:
            raise SystemExit(
                f"Unexpected counts: restaurants={summary.db_restaurant_count}, "
                f"dishes={summary.db_dish_count}"
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
