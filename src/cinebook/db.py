"""MongoDB connection, indexing, and seat-grid helpers."""

from __future__ import annotations

import string
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, MongoClient
from pymongo.database import Database


def create_mongo_client(mongo_uri: str) -> MongoClient[dict[str, Any]]:
    return MongoClient(mongo_uri, serverSelectionTimeoutMS=3000, tz_aware=True)


def ensure_indexes(db: Database[dict[str, Any]]) -> None:
    db.movies.create_index([("slug", ASCENDING)], unique=True)
    db.movies.create_index([("genre", ASCENDING), ("language", ASCENDING)])
    db.showtimes.create_index([("movie_id", ASCENDING), ("starts_at", ASCENDING)])
    db.bookings.create_index([("booking_code", ASCENDING)], unique=True)
    db.bookings.create_index([("customer_email", ASCENDING)])
    db.bookings.create_index([("showtime_id", ASCENDING)])


def ping_database(db: Database[dict[str, Any]]) -> bool:
    try:
        db.command("ping")
        return True
    except Exception:
        return False


def parse_object_id(raw_id: str) -> ObjectId | None:
    try:
        return ObjectId(raw_id)
    except (InvalidId, TypeError):
        return None


def utc_now() -> datetime:
    return datetime.now(UTC)


def to_utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_iso_utc(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    parsed = datetime.fromisoformat(normalized)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def build_valid_seats(rows: int, cols: int) -> set[str]:
    return {f"{string.ascii_uppercase[r]}{c}" for r in range(rows) for c in range(1, cols + 1)}


def make_slug(title: str, language: str) -> str:
    raw = f"{title} {language}".lower()
    cleaned = "".join(ch if ch.isalnum() else "-" for ch in raw)
    return "-".join(part for part in cleaned.split("-") if part)
