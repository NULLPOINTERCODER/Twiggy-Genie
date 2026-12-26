from __future__ import annotations

import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from app.models.profile import UserProfile

# Commands that mutate cart/order state or refer to prior turn context must NEVER
# be served from the search response cache.
_NON_CACHEABLE_PATTERNS = re.compile(
    r"\b("
    r"add|cart|remove|delete|clear|update|replace|make it|two|three|"
    r"preview|confirm|place|order it|yes|yep|yeah|sure|ok|okay|nope|no\b.*place|"
    r"track|status|cancel|history|checkout|pay"
    r")\b",
    re.IGNORECASE,
)


def normalize_query_text(text: str) -> str:
    cleaned = re.sub(r"[^\w\s₹]", " ", (text or "").strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def is_cacheable_search_message(text: str) -> bool:
    """Only cache standalone read-only food search queries."""
    norm = normalize_query_text(text)
    if len(norm) < 3 or len(norm) > 200:
        return False
    return _NON_CACHEABLE_PATTERNS.search(norm) is None


def build_search_cache_key(message: str, profile: UserProfile) -> tuple[Any, ...]:
    """Build a profile-scoped cache key so users never share unsafe results."""
    lat = round(profile.latitude, 3) if profile.latitude is not None else None
    lng = round(profile.longitude, 3) if profile.longitude is not None else None
    allergens = tuple(sorted(a.strip().lower() for a in (profile.allergens or [])))
    return (
        normalize_query_text(message),
        profile.city,
        profile.diet,
        allergens,
        profile.default_budget,
        lat,
        lng,
    )


@dataclass
class CachedSearchEntry:
    assistant_text: str
    search_result: dict[str, Any]
    tool_summary: str
    expires_at: float


class SearchResponseCache:
    """Bounded in-memory TTL cache for repeated search_restaurants agent turns."""

    def __init__(self, ttl_seconds: int = 300, max_entries: int = 512) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._store: OrderedDict[tuple[Any, ...], CachedSearchEntry] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key: tuple[Any, ...]) -> CachedSearchEntry | None:
        if self.ttl_seconds <= 0:
            self.misses += 1
            return None
        entry = self._store.get(key)
        if entry is None:
            self.misses += 1
            return None
        if entry.expires_at <= time.monotonic():
            self._store.pop(key, None)
            self.misses += 1
            return None
        self._store.move_to_end(key)
        self.hits += 1
        return entry

    def set(
        self,
        key: tuple[Any, ...],
        *,
        assistant_text: str,
        search_result: dict[str, Any],
        tool_summary: str,
        ttl_seconds: int | None = None,
    ) -> None:
        ttl = self.ttl_seconds if ttl_seconds is None else ttl_seconds
        if ttl <= 0 or not assistant_text.strip():
            return
        now = time.monotonic()
        # Evict oldest entries if at capacity
        while len(self._store) >= self.max_entries:
            self._store.popitem(last=False)
        self._store[key] = CachedSearchEntry(
            assistant_text=assistant_text,
            search_result=search_result,
            tool_summary=tool_summary,
            expires_at=now + ttl,
        )
        self._store.move_to_end(key)

    def clear(self) -> None:
        self._store.clear()
        self.hits = 0
        self.misses = 0

    def stats(self) -> dict[str, int]:
        now = time.monotonic()
        # Purge expired count lazily on stats read
        expired = [k for k, v in self._store.items() if v.expires_at <= now]
        for k in expired:
            self._store.pop(k, None)
        return {
            "entries": len(self._store),
            "hits": self.hits,
            "misses": self.misses,
            "ttl_seconds": self.ttl_seconds,
        }


search_cache = SearchResponseCache()
