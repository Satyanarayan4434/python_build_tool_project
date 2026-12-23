"""Idempotent sample data seeding for CineBook."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from cinebook.config import Settings
from cinebook.db import create_mongo_client, ensure_indexes, make_slug, to_utc_iso, utc_now

SAMPLE_MOVIES: list[dict[str, Any]] = [
    {
        "title": "Dune: Messiah",
        "genre": "Sci-Fi",
        "language": "English",
        "duration_mins": 156,
        "rating": 8.8,
        "certificate": "UA",
        "synopsis": (
            "Years into his reign, Paul Atreides faces quiet conspiracies across "
            "Arrakis as empire and prophecy collide."
        ),
        "poster_color": "#b45309",
        "poster_url": None,
    },
    {
        "title": "Monsoon Express",
        "genre": "Thriller",
        "language": "Hindi",
        "duration_mins": 134,
        "rating": 8.2,
        "certificate": "UA",
        "synopsis": (
            "A night-train inspector uncovers a missing manifest aboard an overnight "
            "Mumbai to Goa express stalled by heavy rain."
        ),
        "poster_color": "#1e4e5f",
        "poster_url": None,
    },
    {
        "title": "Kanchana's Lantern",
        "genre": "Drama",
        "language": "Tamil",
        "duration_mins": 142,
        "rating": 8.5,
        "certificate": "U",
        "synopsis": (
            "An archivist returns to a coastal town to restore a silent-era cinema "
            "and pieces together the family story left inside its reels."
        ),
        "poster_color": "#9a3412",
        "poster_url": None,
    },
    {
        "title": "Paper Satellites",
        "genre": "Comedy",
        "language": "English",
        "duration_mins": 112,
        "rating": 7.9,
        "certificate": "U",
        "synopsis": (
            "Four college radio engineers accidentally broadcast a neighborhood quiz "
            "show onto a local weather relay."
        ),
        "poster_color": "#2f6f4e",
        "poster_url": None,
    },
    {
        "title": "Midnight Raga",
        "genre": "Drama",
        "language": "Hindi",
        "duration_mins": 128,
        "rating": 8.4,
        "certificate": "U",
        "synopsis": (
            "A retired tabla teacher and a jazz drummer share one studio night "
            "to record a farewell album before the hall closes."
        ),
        "poster_color": "#7c2d12",
        "poster_url": None,
    },
    {
        "title": "Orbital Drift",
        "genre": "Sci-Fi",
        "language": "Telugu",
        "duration_mins": 149,
        "rating": 8.6,
        "certificate": "UA",
        "synopsis": (
            "When a lunar relay drops offline, two flight controllers improvise "
            "a manual return window with limited fuel."
        ),
        "poster_color": "#374151",
        "poster_url": None,
    },
]

SHOWTIME_SLOTS = [
    (0, 8, 30, "Audi 1", "IMAX", 360.0, 6, 8, ["A3", "A4", "C5"]),
    (0, 12, 0, "Audi 2", "2D", 220.0, 6, 8, ["B2", "B3"]),
    (1, 5, 30, "Audi 1", "3D", 280.0, 6, 8, ["D4"]),
    (1, 14, 30, "Audi 3", "2D", 240.0, 5, 8, []),
    (2, 10, 45, "Audi 2", "IMAX", 340.0, 6, 8, ["C3", "C4"]),
]


def _slot_time(day_offset: int, hour: int, minute: int) -> str:
    now = utc_now()
    base = datetime(now.year, now.month, now.day, hour, minute, tzinfo=UTC)
    candidate = base + timedelta(days=day_offset)
    if candidate <= now + timedelta(minutes=30):
        candidate += timedelta(days=1)
    return to_utc_iso(candidate)


def seed_database(db: Database[dict[str, Any]]) -> dict[str, int]:
    """Insert sample movies and upcoming showtimes if collections are empty."""
    ensure_indexes(db)
    movies_added = 0
    showtimes_added = 0

    for idx, sample in enumerate(SAMPLE_MOVIES):
        slug = make_slug(sample["title"], sample["language"])
        existing = db.movies.find_one({"slug": slug})
        if existing:
            movie_id = existing["_id"]
        else:
            doc = {**sample, "slug": slug, "created_at": to_utc_iso(utc_now())}
            try:
                movie_id = db.movies.insert_one(doc).inserted_id
                movies_added += 1
            except DuplicateKeyError:
                existing = db.movies.find_one({"slug": slug})
                if existing is None:
                    raise
                movie_id = existing["_id"]

        if db.showtimes.count_documents({"movie_id": movie_id}) == 0:
            picked_slots = SHOWTIME_SLOTS[idx % 2 : idx % 2 + 3]
            for day_offset, hour, minute, screen, fmt, price, rows, cols, prebooked in picked_slots:
                starts_at = _slot_time(day_offset, hour, minute)
                result = db.showtimes.update_one(
                    {"movie_id": movie_id, "screen": screen, "format": fmt, "starts_at": starts_at},
                    {
                        "$setOnInsert": {
                            "price": price,
                            "rows": rows,
                            "cols": cols,
                            "booked_seats": list(prebooked),
                            "created_at": to_utc_iso(utc_now()),
                        }
                    },
                    upsert=True,
                )
                if result.upserted_id is not None:
                    showtimes_added += 1

    return {"movies_added": movies_added, "showtimes_added": showtimes_added}


def main() -> None:
    settings = Settings.from_env()
    client = create_mongo_client(settings.mongo_uri)
    try:
        db = client[settings.mongo_db]
        result = seed_database(db)
        print(
            f"Seeded database '{settings.mongo_db}': "
            f"{result['movies_added']} movies, {result['showtimes_added']} showtimes added."
        )
    finally:
        client.close()


if __name__ == "__main__":
    main()
