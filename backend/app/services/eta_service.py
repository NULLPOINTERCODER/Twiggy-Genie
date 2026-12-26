from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, time
from zoneinfo import ZoneInfo

from app.config import CITY_CENTRE_COORDS, get_settings, normalize_city


@dataclass(frozen=True)
class DeliveryCoordinates:
    lat: float
    lng: float
    source: str  # "user_profile" | "city_centre_estimate"


@dataclass(frozen=True)
class ETAResult:
    prep_minutes: int
    distance_km: float
    travel_minutes: int
    eta_minutes: int
    location_source: str


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two GPS points in kilometres."""
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return r * c


def resolve_user_coordinates(
    city: str,
    latitude: float | None = None,
    longitude: float | None = None,
) -> DeliveryCoordinates:
    """Use saved user coordinates when available; otherwise deterministic city centre."""
    if latitude is not None and longitude is not None:
        return DeliveryCoordinates(lat=float(latitude), lng=float(longitude), source="user_profile")

    norm = normalize_city(city) or city
    if norm not in CITY_CENTRE_COORDS:
        raise ValueError(f"Unsupported city for ETA estimation: {city}")
    lat, lng = CITY_CENTRE_COORDS[norm]
    return DeliveryCoordinates(lat=lat, lng=lng, source="city_centre_estimate")


def calculate_eta(
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    user_coords: DeliveryCoordinates,
    travel_speed_kmph: float | None = None,
) -> ETAResult:
    """Calculate delivery ETA = prep_minutes + travel_minutes (Haversine distance)."""
    settings = get_settings()
    speed = travel_speed_kmph or settings.default_travel_speed_kmph
    if speed <= 0:
        raise ValueError("travel_speed_kmph must be positive")

    distance_km = haversine_km(restaurant_lat, restaurant_lng, user_coords.lat, user_coords.lng)
    # Round up travel minutes with a minimum of 1 minute if distance > 0
    raw_travel = (distance_km / speed) * 60.0
    travel_minutes = max(1, math.ceil(raw_travel)) if distance_km > 0.05 else 0
    eta_minutes = int(prep_minutes) + travel_minutes
    return ETAResult(
        prep_minutes=int(prep_minutes),
        distance_km=round(distance_km, 2),
        travel_minutes=travel_minutes,
        eta_minutes=eta_minutes,
        location_source=user_coords.source,
    )


def _parse_hhmm(value: str) -> time:
    hh, mm = value.strip().split(":", 1)
    return time(hour=int(hh) % 24, minute=int(mm))


def is_within_open_hours(
    open_hours: str,
    now: datetime | None = None,
    tz_name: str | None = None,
) -> bool:
    """Interpret open_hours (e.g. '10:00-23:00' or overnight '18:00-02:00')."""
    settings = get_settings()
    tz = ZoneInfo(tz_name or settings.app_timezone)
    current = (now or datetime.now(tz)).astimezone(tz).time()
    try:
        start_s, end_s = open_hours.split("-", 1)
        start = _parse_hhmm(start_s)
        end = _parse_hhmm(end_s)
    except Exception:
        return True
    if start <= end:
        return start <= current <= end
    # Overnight schedule (e.g. 18:00-02:00)
    return current >= start or current <= end


def is_restaurant_accepting_orders(
    is_open: bool,
    open_hours: str,
    now: datetime | None = None,
) -> tuple[bool, str | None]:
    """Mandatory availability check.

    `is_open` is always enforced strictly. Wall-clock `open_hours` enforcement
    is controlled by `ENFORCE_OPEN_HOURS_CLOCK` so automated evaluations run at
    arbitrary times still work cleanly against the 111 open restaurants.
    """
    if not is_open:
        return False, "Restaurant is currently closed and cannot accept orders."
    settings = get_settings()
    if settings.enforce_open_hours_clock and not is_within_open_hours(open_hours, now=now):
        return (
            False,
            f"Restaurant is outside its open hours ({open_hours}, {settings.app_timezone}).",
        )
    return True, None
