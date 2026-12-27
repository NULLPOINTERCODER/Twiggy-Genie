from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root: .../Indian AI
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database
    database_url: str = "sqlite+aiosqlite:///./twiggy_dev.db"

    # Groq AI
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_timeout_seconds: float = 30.0
    groq_max_retries: int = 2
    agent_max_tool_calls: int = 12

    # Auth
    jwt_secret: str = "dev-insecure-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 1440

    # CORS / Frontend
    frontend_url: str = "http://localhost:5173"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # App
    environment: str = "development"
    app_timezone: str = "Asia/Kolkata"

    # Commerce / ETA / Order rules
    order_confirmation_ttl_seconds: int = 600
    default_travel_speed_kmph: float = 25.0
    base_delivery_fee_inr: int = 30
    high_value_order_threshold_inr: int = 2000
    enforce_open_hours_clock: bool = False

    # Order lifecycle simulator
    order_simulator_interval_seconds: int = 30
    order_simulator_enabled: bool = True

    # Search response caching (saves Groq API tokens on repeated searches)
    search_cache_ttl_seconds: int = 300

    # Dataset path
    dataset_dir: str = str(PROJECT_ROOT / "data" / "source" / "twiggy_genie_v1")

    @property
    def cors_origin_list(self) -> List[str]:
        candidates = [o.strip().rstrip("/") for o in self.cors_origins.split(",")]
        if self.frontend_url:
            candidates.append(self.frontend_url.strip().rstrip("/"))

        seen: set[str] = set()
        origins: List[str] = []
        for origin in candidates:
            # Never combine wildcard origins with allow_credentials=True.
            if not origin or origin == "*" or origin in seen:
                continue
            seen.add(origin)
            origins.append(origin)
        return origins

    @property
    def resolved_dataset_dir(self) -> Path:
        p = Path(self.dataset_dir)
        if not p.is_absolute():
            p = (BACKEND_DIR / p).resolve()
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()


# Deterministic city-centre coordinates derived from the mean lat/lng of the
# 20 dataset restaurants in each supported city. Used strictly as an estimation
# fallback when a user (e.g. an evaluation token user) has no saved coordinates.
CITY_CENTRE_COORDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9680, 77.5871),
    "Chennai": (13.0689, 80.2747),
    "Delhi": (28.6225, 77.2146),
    "Hyderabad": (17.3892, 78.4804),
    "Mumbai": (19.0590, 72.8782),
    "Pune": (18.5116, 73.8745),
}

SUPPORTED_CITIES = tuple(sorted(CITY_CENTRE_COORDS.keys()))
SUPPORTED_DIETS = ("veg", "nonveg", "jain", "eggetarian")
CANONICAL_ALLERGENS = (
    "dairy",
    "gluten",
    "soy",
    "peanut",
    "tree_nut",
    "egg",
    "shellfish",
)


def normalize_city(city: str | None) -> str | None:
    if not city:
        return None
    cleaned = city.strip()
    aliases = {
        "bangalore": "Bengaluru",
        "bengaluru": "Bengaluru",
        "bombay": "Mumbai",
        "mumbai": "Mumbai",
        "new delhi": "Delhi",
        "delhi": "Delhi",
        "hyderabad": "Hyderabad",
        "madras": "Chennai",
        "chennai": "Chennai",
        "pune": "Pune",
    }
    return aliases.get(cleaned.lower(), cleaned)
