from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Text
from sqlalchemy.dialects.postgresql import ARRAY

# Native PostgreSQL TEXT[] on Neon; JSON array fallback for offline SQLite tests.
StringList = ARRAY(Text).with_variant(JSON(), "sqlite")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
