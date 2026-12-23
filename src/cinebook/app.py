"""FastAPI application factory and REST endpoints for CineBook (Tier 2)."""

from __future__ import annotations

import hmac
import logging
import re
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from cinebook import __version__
from cinebook.config import Settings
from cinebook.db import (
    build_valid_seats,
    create_mongo_client,
    ensure_indexes,
    make_slug,
    parse_iso_utc,
    parse_object_id,
    ping_database,
    to_utc_iso,
    utc_now,
)
from cinebook.schemas import BookingCancel, BookingCreate, MovieCreate, ShowtimeCreate
from cinebook.seed import seed_database

logger = logging.getLogger(__name__)
BOOKING_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _resolve_frontend_dir() -> Path | None:
    repo_frontend = Path(__file__).resolve().parents[2] / "frontend"
    if (repo_frontend / "index.html").is_file():
        return repo_frontend
    packaged_static = Path(__file__).resolve().parent / "static"
    if (packaged_static / "index.html").is_file():
        return packaged_static
    return None


def _serialize_movie(doc: dict[str, Any], next_showtime: str | None = None) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "title": doc["title"],
        "genre": doc["genre"],
        "language": doc["language"],
        "duration_mins": doc["duration_mins"],
        "rating": doc.get("rating", 0.0),
        "certificate": doc.get("certificate", "UA"),
        "synopsis": doc["synopsis"],
        "poster_color": doc.get("poster_color", "#b45309"),
        "poster_url": doc.get("poster_url"),
        "created_at": doc.get("created_at"),
        "next_showtime": next_showtime,
    }


def _serialize_showtime(doc: dict[str, Any]) -> dict[str, Any]:
    rows = int(doc["rows"])
    cols = int(doc["cols"])
    booked = sorted(doc.get("booked_seats", []), key=lambda s: (s[0], int(s[1:])))
    total_seats = rows * cols
    return {
        "id": str(doc["_id"]),
        "movie_id": str(doc["movie_id"]),
        "screen": doc["screen"],
        "format": doc["format"],
        "starts_at": doc["starts_at"],
        "price": doc["price"],
        "rows": rows,
        "cols": cols,
        "booked_seats": booked,
        "total_seats": total_seats,
        "available_seats": max(0, total_seats - len(booked)),
    }


def _serialize_booking(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "booking_code": doc["booking_code"],
        "showtime_id": str(doc["showtime_id"]),
        "movie_id": str(doc["movie_id"]),
        "movie_title": doc["movie_title"],
        "screen": doc["screen"],
        "format": doc["format"],
        "starts_at": doc["starts_at"],
        "seats": doc["seats"],
        "unit_price": doc["unit_price"],
        "total_amount": doc["total_amount"],
        "customer_name": doc["customer_name"],
        "customer_email": doc["customer_email"],
        "status": doc["status"],
        "created_at": doc["created_at"],
        "cancelled_at": doc.get("cancelled_at"),
    }


def _generate_booking_code() -> str:
    return "CB-" + "".join(secrets.choice(BOOKING_CODE_ALPHABET) for _ in range(8))


def _is_valid_admin_key(provided: str | None, configured: str) -> bool:
    if not configured or not provided:
        return False
    return hmac.compare_digest(provided, configured)


def create_app(
    settings: Settings | None = None,
    db_override: Database[dict[str, Any]] | None = None,
) -> FastAPI:
    cfg = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        client = None
        if db_override is not None:
            app.state.db = db_override
            ensure_indexes(db_override)
        else:
            client = create_mongo_client(cfg.mongo_uri)
            db = client[cfg.mongo_db]
            app.state.db = db
            try:
                ensure_indexes(db)
                if cfg.auto_seed and db.movies.count_documents({}) == 0:
                    seed_database(db)
            except PyMongoError:
                logger.warning("MongoDB unavailable at startup; readiness probe will report 503.")
        app.state.settings = cfg
        try:
            yield
        finally:
            if client is not None:
                client.close()

    app = FastAPI(
        title="CineBook API",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Admin-Key"],
    )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.exception_handler(PyMongoError)
    async def handle_mongo_error(_request: Request, exc: PyMongoError) -> JSONResponse:
        logger.exception("Database operation failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "Database is temporarily unavailable."},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An unexpected server error occurred."},
        )

    def get_db(request: Request) -> Database[dict[str, Any]]:
        return request.app.state.db

    def require_admin(x_admin_key: str | None = Header(default=None)) -> None:
        if not cfg.admin_api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Admin API key is not configured on the server.",
            )
        if not _is_valid_admin_key(x_admin_key, cfg.admin_api_key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid admin key.",
            )

    # ---- Health & Readiness ----

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "cinebook", "version": __version__}

    @app.get("/api/ready")
    def ready(db: Database[dict[str, Any]] = Depends(get_db)) -> JSONResponse:
        if ping_database(db):
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={"status": "ready", "database": "connected"},
            )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unavailable", "database": "disconnected"},
        )

    # ---- Movies ----

    @app.get("/api/movies")
    def list_movies(
        q: str | None = Query(default=None, max_length=100),
        genre: str | None = Query(default=None, max_length=40),
        language: str | None = Query(default=None, max_length=40),
        db: Database[dict[str, Any]] = Depends(get_db),
    ) -> dict[str, Any]:
        query: dict[str, Any] = {}
        if genre and genre.strip():
            query["genre"] = genre.strip()
        if language and language.strip():
            query["language"] = language.strip()
        if q and q.strip():
            pattern = re.escape(q.strip())
            query["$or"] = [
                {"title": {"$regex": pattern, "$options": "i"}},
                {"synopsis": {"$regex": pattern, "$options": "i"}},
            ]

        movies = list(db.movies.find(query).sort("title", ASCENDING))
        now_iso = to_utc_iso(utc_now())
        items = []
        for movie in movies:
            upcoming = db.showtimes.find_one(
                {"movie_id": movie["_id"], "starts_at": {"$gte": now_iso}},
                sort=[("starts_at", ASCENDING)],
            )
            items.append(_serialize_movie(movie, upcoming["starts_at"] if upcoming else None))

        return {
            "movies": items,
            "genres": sorted(db.movies.distinct("genre")),
            "languages": sorted(db.movies.distinct("language")),
        }

    @app.get("/api/movies/{movie_id}")
    def get_movie(movie_id: str, db: Database[dict[str, Any]] = Depends(get_db)) -> dict[str, Any]:
        oid = parse_object_id(movie_id)
        if oid is None:
            raise HTTPException(status_code=400, detail="Invalid movie ID.")
        movie = db.movies.find_one({"_id": oid})
        if movie is None:
            raise HTTPException(status_code=404, detail="Movie not found.")
        showtimes = list(db.showtimes.find({"movie_id": oid}).sort("starts_at", ASCENDING))
        return {
            "movie": _serialize_movie(movie, showtimes[0]["starts_at"] if showtimes else None),
            "showtimes": [_serialize_showtime(s) for s in showtimes],
        }

    @app.get("/api/showtimes/{showtime_id}")
    def get_showtime(
        showtime_id: str, db: Database[dict[str, Any]] = Depends(get_db)
    ) -> dict[str, Any]:
        oid = parse_object_id(showtime_id)
        if oid is None:
            raise HTTPException(status_code=400, detail="Invalid showtime ID.")
        showtime = db.showtimes.find_one({"_id": oid})
        if showtime is None:
            raise HTTPException(status_code=404, detail="Showtime not found.")
        movie = db.movies.find_one({"_id": showtime["movie_id"]})
        return {
            "showtime": _serialize_showtime(showtime),
            "movie": _serialize_movie(movie) if movie else None,
        }

    # ---- Bookings ----

    @app.post("/api/bookings", status_code=status.HTTP_201_CREATED)
    def create_booking(
        payload: BookingCreate, db: Database[dict[str, Any]] = Depends(get_db)
    ) -> dict[str, Any]:
        showtime_oid = parse_object_id(payload.showtime_id)
        if showtime_oid is None:
            raise HTTPException(status_code=400, detail="Invalid showtime ID.")

        showtime = db.showtimes.find_one({"_id": showtime_oid})
        if showtime is None:
            raise HTTPException(status_code=404, detail="Showtime not found.")

        if parse_iso_utc(showtime["starts_at"]) <= utc_now():
            raise HTTPException(status_code=400, detail="This showtime has already started.")

        valid_seats = build_valid_seats(int(showtime["rows"]), int(showtime["cols"]))
        invalid_seats = [seat for seat in payload.seats if seat not in valid_seats]
        if invalid_seats:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid seat(s) for this screen: {', '.join(invalid_seats)}.",
            )

        # Atomic conditional update prevents concurrent double-booking without replica-set txns.
        updated_showtime = db.showtimes.find_one_and_update(
            {"_id": showtime_oid, "booked_seats": {"$nin": payload.seats}},
            {"$addToSet": {"booked_seats": {"$each": payload.seats}}},
            return_document=ReturnDocument.AFTER,
        )
        if updated_showtime is None:
            latest = db.showtimes.find_one({"_id": showtime_oid})
            if latest is None:
                raise HTTPException(status_code=404, detail="Showtime not found.")
            conflicts = sorted(set(latest.get("booked_seats", [])) & set(payload.seats))
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Seat(s) already booked: {', '.join(conflicts)}.",
            )

        movie = db.movies.find_one({"_id": showtime["movie_id"]})
        unit_price = round(float(showtime["price"]), 2)
        total_amount = round(unit_price * len(payload.seats), 2)
        booking_doc: dict[str, Any] = {
            "booking_code": _generate_booking_code(),
            "showtime_id": showtime_oid,
            "movie_id": showtime["movie_id"],
            "movie_title": movie["title"] if movie else "Unknown Movie",
            "screen": showtime["screen"],
            "format": showtime["format"],
            "starts_at": showtime["starts_at"],
            "seats": payload.seats,
            "unit_price": unit_price,
            "total_amount": total_amount,
            "customer_name": payload.customer_name,
            "customer_email": payload.customer_email,
            "status": "confirmed",
            "created_at": to_utc_iso(utc_now()),
            "cancelled_at": None,
        }

        try:
            inserted_id = None
            for _ in range(3):
                try:
                    inserted_id = db.bookings.insert_one(booking_doc).inserted_id
                    break
                except DuplicateKeyError:
                    booking_doc["booking_code"] = _generate_booking_code()
            if inserted_id is None:
                raise HTTPException(
                    status_code=500, detail="Could not generate unique booking code."
                )
        except Exception:
            # Release reserved seats if persisting the booking fails.
            db.showtimes.update_one(
                {"_id": showtime_oid},
                {"$pullAll": {"booked_seats": payload.seats}},
            )
            raise

        booking_doc["_id"] = inserted_id
        return {
            "booking": _serialize_booking(booking_doc),
            "showtime": _serialize_showtime(updated_showtime),
        }

    @app.get("/api/bookings")
    def find_bookings_by_email(
        email: str = Query(min_length=5, max_length=120),
        db: Database[dict[str, Any]] = Depends(get_db),
    ) -> dict[str, Any]:
        normalized = email.strip().lower()
        docs = list(db.bookings.find({"customer_email": normalized}).sort("created_at", DESCENDING))
        return {"bookings": [_serialize_booking(d) for d in docs]}

    @app.get("/api/bookings/{booking_code}")
    def get_booking(
        booking_code: str, db: Database[dict[str, Any]] = Depends(get_db)
    ) -> dict[str, Any]:
        code = booking_code.strip().upper()
        doc = db.bookings.find_one({"booking_code": code})
        if doc is None:
            raise HTTPException(status_code=404, detail="Booking not found.")
        return {"booking": _serialize_booking(doc)}

    @app.post("/api/bookings/{booking_code}/cancel")
    def cancel_booking(
        booking_code: str,
        payload: BookingCancel,
        x_admin_key: str | None = Header(default=None),
        db: Database[dict[str, Any]] = Depends(get_db),
    ) -> dict[str, Any]:
        code = booking_code.strip().upper()
        existing = db.bookings.find_one({"booking_code": code})
        if existing is None:
            raise HTTPException(status_code=404, detail="Booking not found.")

        is_admin = _is_valid_admin_key(x_admin_key, cfg.admin_api_key)
        email_matches = payload.customer_email is not None and hmac.compare_digest(
            payload.customer_email, existing["customer_email"]
        )
        if not (is_admin or email_matches):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Provide the matching booking email or admin key to cancel.",
            )

        cancelled = db.bookings.find_one_and_update(
            {"_id": existing["_id"], "status": "confirmed"},
            {"$set": {"status": "cancelled", "cancelled_at": to_utc_iso(utc_now())}},
            return_document=ReturnDocument.AFTER,
        )
        if cancelled is None:
            raise HTTPException(status_code=409, detail="Booking is already cancelled.")

        db.showtimes.update_one(
            {"_id": existing["showtime_id"]},
            {"$pullAll": {"booked_seats": existing["seats"]}},
        )
        return {"booking": _serialize_booking(cancelled)}

    # ---- Admin Management ----

    @app.get("/api/admin/overview", dependencies=[Depends(require_admin)])
    def admin_overview(db: Database[dict[str, Any]] = Depends(get_db)) -> dict[str, Any]:
        confirmed = list(db.bookings.find({"status": "confirmed"}))
        total_revenue = round(sum(float(b.get("total_amount", 0.0)) for b in confirmed), 2)
        tickets_sold = sum(len(b.get("seats", [])) for b in confirmed)
        movies = list(db.movies.find().sort("title", ASCENDING))
        movie_titles = {m["_id"]: m["title"] for m in movies}
        showtimes = list(db.showtimes.find().sort("starts_at", ASCENDING))
        all_bookings = list(db.bookings.find().sort("created_at", DESCENDING).limit(100))

        return {
            "stats": {
                "total_movies": len(movies),
                "total_showtimes": len(showtimes),
                "confirmed_bookings": len(confirmed),
                "cancelled_bookings": db.bookings.count_documents({"status": "cancelled"}),
                "tickets_sold": tickets_sold,
                "total_revenue": total_revenue,
            },
            "movies": [_serialize_movie(m) for m in movies],
            "showtimes": [
                {
                    **_serialize_showtime(s),
                    "movie_title": movie_titles.get(s["movie_id"], "Unknown Movie"),
                }
                for s in showtimes
            ],
            "bookings": [_serialize_booking(b) for b in all_bookings],
        }

    @app.post(
        "/api/admin/movies",
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_admin)],
    )
    def create_movie(
        payload: MovieCreate, db: Database[dict[str, Any]] = Depends(get_db)
    ) -> dict[str, Any]:
        slug = make_slug(payload.title, payload.language)
        doc = {
            **payload.model_dump(),
            "slug": slug,
            "created_at": to_utc_iso(utc_now()),
        }
        try:
            inserted_id = db.movies.insert_one(doc).inserted_id
        except DuplicateKeyError as exc:
            raise HTTPException(
                status_code=409,
                detail="A movie with that title and language already exists.",
            ) from exc
        doc["_id"] = inserted_id
        return {"movie": _serialize_movie(doc)}

    @app.delete("/api/admin/movies/{movie_id}", dependencies=[Depends(require_admin)])
    def delete_movie(
        movie_id: str, db: Database[dict[str, Any]] = Depends(get_db)
    ) -> dict[str, str]:
        oid = parse_object_id(movie_id)
        if oid is None:
            raise HTTPException(status_code=400, detail="Invalid movie ID.")
        movie = db.movies.find_one({"_id": oid})
        if movie is None:
            raise HTTPException(status_code=404, detail="Movie not found.")

        active_bookings = db.bookings.count_documents({"movie_id": oid, "status": "confirmed"})
        if active_bookings > 0:
            raise HTTPException(
                status_code=409,
                detail="Cannot delete a movie that has confirmed bookings.",
            )
        db.showtimes.delete_many({"movie_id": oid})
        db.movies.delete_one({"_id": oid})
        return {"status": "deleted"}

    @app.post(
        "/api/admin/showtimes",
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_admin)],
    )
    def create_showtime(
        payload: ShowtimeCreate, db: Database[dict[str, Any]] = Depends(get_db)
    ) -> dict[str, Any]:
        movie_oid = parse_object_id(payload.movie_id)
        if movie_oid is None:
            raise HTTPException(status_code=400, detail="Invalid movie ID.")
        movie = db.movies.find_one({"_id": movie_oid})
        if movie is None:
            raise HTTPException(status_code=404, detail="Movie not found.")

        starts_at_iso = to_utc_iso(payload.starts_at)
        doc = {
            "movie_id": movie_oid,
            "screen": payload.screen,
            "format": payload.format,
            "starts_at": starts_at_iso,
            "price": payload.price,
            "rows": payload.rows,
            "cols": payload.cols,
            "booked_seats": [],
            "created_at": to_utc_iso(utc_now()),
        }
        inserted_id = db.showtimes.insert_one(doc).inserted_id
        doc["_id"] = inserted_id
        return {"showtime": {**_serialize_showtime(doc), "movie_title": movie["title"]}}

    @app.delete("/api/admin/showtimes/{showtime_id}", dependencies=[Depends(require_admin)])
    def delete_showtime(
        showtime_id: str, db: Database[dict[str, Any]] = Depends(get_db)
    ) -> dict[str, str]:
        oid = parse_object_id(showtime_id)
        if oid is None:
            raise HTTPException(status_code=400, detail="Invalid showtime ID.")
        showtime = db.showtimes.find_one({"_id": oid})
        if showtime is None:
            raise HTTPException(status_code=404, detail="Showtime not found.")
        active_bookings = db.bookings.count_documents({"showtime_id": oid, "status": "confirmed"})
        if active_bookings > 0:
            raise HTTPException(
                status_code=409,
                detail="Cannot delete a showtime that has confirmed bookings.",
            )
        db.showtimes.delete_one({"_id": oid})
        return {"status": "deleted"}

    # ---- Optional standalone frontend serving (Nginx handles this in Docker Compose) ----

    frontend_dir = _resolve_frontend_dir() if cfg.serve_frontend else None
    if frontend_dir is not None:
        app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")

    return app
