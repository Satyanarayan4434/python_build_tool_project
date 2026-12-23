"""API, data-integrity, and security tests for CineBook."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from cinebook.app import create_app
from cinebook.config import Settings
from cinebook.seed import seed_database


def _get_first_movie_and_showtime(client: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    movies = client.get("/api/movies").json()["movies"]
    assert movies
    detail = client.get(f"/api/movies/{movies[0]['id']}").json()
    return detail["movie"], detail["showtimes"][0]


def test_health_and_readiness(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    ready = client.get("/api/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected"
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"


def test_frontend_served_at_root(client: TestClient) -> None:
    index = client.get("/")
    assert index.status_code == 200
    assert "CineBook" in index.text
    assert client.get("/styles.css").status_code == 200
    assert client.get("/app.js").status_code == 200


def test_seed_is_idempotent(db: Database[dict[str, Any]]) -> None:
    first = seed_database(db)
    second = seed_database(db)
    assert first["movies_added"] == 6
    assert first["showtimes_added"] == 18
    assert second["movies_added"] == 0
    assert second["showtimes_added"] == 0


def test_seed_handles_concurrent_duplicate_movie(
    db: Database[dict[str, Any]], monkeypatch: Any
) -> None:
    seed_database(db)
    real_insert = db.movies.insert_one
    raised = False

    def race_once(doc: dict[str, Any]) -> Any:
        nonlocal raised
        if not raised:
            raised = True
            real_insert(doc)
            raise DuplicateKeyError("simulated concurrent insert")
        return real_insert(doc)

    db.movies.delete_many({})
    db.showtimes.delete_many({})
    monkeypatch.setattr(db.movies, "insert_one", race_once)
    result = seed_database(db)
    assert result["movies_added"] == 5
    assert db.movies.count_documents({}) == 6
    assert db.showtimes.count_documents({}) == 18


def test_list_and_filter_movies(client: TestClient) -> None:
    res = client.get("/api/movies?genre=Sci-Fi&language=English")
    assert res.status_code == 200
    titles = [m["title"] for m in res.json()["movies"]]
    assert titles == ["Dune: Messiah"]

    # Regex special characters in search must not fail with 500.
    special = client.get("/api/movies?q=[unclosed(regex")
    assert special.status_code == 200
    assert special.json()["movies"] == []


def test_invalid_ids_return_400_and_missing_return_404(client: TestClient) -> None:
    assert client.get("/api/movies/not-an-id").status_code == 400
    assert client.get("/api/movies/000000000000000000000000").status_code == 404
    assert client.get("/api/showtimes/not-an-id").status_code == 400
    assert client.get("/api/bookings/CB-UNKNOWN").status_code == 404


def test_booking_lifecycle_and_double_booking_protection(client: TestClient) -> None:
    _, showtime = _get_first_movie_and_showtime(client)
    available = [
        f"{chr(65 + r)}{c}"
        for r in range(showtime["rows"])
        for c in range(1, showtime["cols"] + 1)
        if f"{chr(65 + r)}{c}" not in showtime["booked_seats"]
    ]
    picked = [available[0], available[1]]

    created = client.post(
        "/api/bookings",
        json={
            "showtime_id": showtime["id"],
            "seats": [picked[1].lower(), picked[0].lower()],
            "customer_name": "Asha Verma",
            "customer_email": "ASHA@Example.com",
            "total_amount": 1,  # ignored by server
        },
    )
    assert created.status_code == 201
    booking = created.json()["booking"]
    assert booking["seats"] == sorted(picked, key=lambda s: (s[0], int(s[1:])))
    assert booking["customer_email"] == "asha@example.com"
    assert booking["total_amount"] == round(showtime["price"] * 2, 2)

    # Double booking the same seat must return 409 Conflict.
    conflict = client.post(
        "/api/bookings",
        json={
            "showtime_id": showtime["id"],
            "seats": [picked[0]],
            "customer_name": "Ravi Kumar",
            "customer_email": "ravi@example.com",
        },
    )
    assert conflict.status_code == 409
    assert picked[0] in conflict.json()["detail"]

    # Lookup by code and by email.
    code = booking["booking_code"]
    assert client.get(f"/api/bookings/{code.lower()}").status_code == 200
    by_email = client.get("/api/bookings?email=asha@example.com").json()["bookings"]
    assert [b["booking_code"] for b in by_email] == [code]

    # Wrong email cannot cancel.
    denied = client.post(f"/api/bookings/{code}/cancel", json={"customer_email": "other@x.com"})
    assert denied.status_code == 403

    # Matching email cancels and releases seats.
    cancelled = client.post(
        f"/api/bookings/{code}/cancel",
        json={"customer_email": "asha@example.com"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["booking"]["status"] == "cancelled"

    # Repeating cancel returns 409.
    again = client.post(
        f"/api/bookings/{code}/cancel",
        json={"customer_email": "asha@example.com"},
    )
    assert again.status_code == 409

    # Released seats can be booked again.
    rebook = client.post(
        "/api/bookings",
        json={
            "showtime_id": showtime["id"],
            "seats": [picked[0]],
            "customer_name": "Ravi Kumar",
            "customer_email": "ravi@example.com",
        },
    )
    assert rebook.status_code == 201


def test_booking_validation_and_seat_bounds(client: TestClient) -> None:
    _, showtime = _get_first_movie_and_showtime(client)

    dup = client.post(
        "/api/bookings",
        json={
            "showtime_id": showtime["id"],
            "seats": ["A1", "a1"],
            "customer_name": "Test User",
            "customer_email": "test@example.com",
        },
    )
    assert dup.status_code == 422

    oob = client.post(
        "/api/bookings",
        json={
            "showtime_id": showtime["id"],
            "seats": ["L16"],
            "customer_name": "Test User",
            "customer_email": "test@example.com",
        },
    )
    assert oob.status_code == 400


def test_past_showtime_cannot_be_booked(client: TestClient, admin_headers: dict[str, str]) -> None:
    movie, _ = _get_first_movie_and_showtime(client)
    past = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    created_show = client.post(
        "/api/admin/showtimes",
        headers=admin_headers,
        json={
            "movie_id": movie["id"],
            "screen": "Audi 9",
            "format": "2D",
            "starts_at": past,
            "price": 150,
            "rows": 4,
            "cols": 4,
        },
    )
    assert created_show.status_code == 201
    res = client.post(
        "/api/bookings",
        json={
            "showtime_id": created_show.json()["showtime"]["id"],
            "seats": ["A1"],
            "customer_name": "Late Viewer",
            "customer_email": "late@example.com",
        },
    )
    assert res.status_code == 400


def test_booking_rollback_if_insert_fails(
    db: Database[dict[str, Any]], client: TestClient, monkeypatch: Any
) -> None:
    _, showtime = _get_first_movie_and_showtime(client)
    seat = "F8"

    def fail_insert(_doc: dict[str, Any]) -> Any:
        raise RuntimeError("simulated write failure")

    monkeypatch.setattr(db.bookings, "insert_one", fail_insert)
    client_no_raise = TestClient(client.app, raise_server_exceptions=False)
    res = client_no_raise.post(
        "/api/bookings",
        json={
            "showtime_id": showtime["id"],
            "seats": [seat],
            "customer_name": "Test Rollback",
            "customer_email": "rollback@example.com",
        },
    )
    assert res.status_code == 500
    after = client.get(f"/api/showtimes/{showtime['id']}").json()["showtime"]
    assert seat not in after["booked_seats"]


def test_admin_auth_crud_and_delete_protection(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    assert client.get("/api/admin/overview").status_code == 401
    assert client.get("/api/admin/overview", headers={"X-Admin-Key": "wrong"}).status_code == 401

    bad_url = client.post(
        "/api/admin/movies",
        headers=admin_headers,
        json={
            "title": "XSS Attempt",
            "genre": "Drama",
            "language": "English",
            "duration_mins": 90,
            "synopsis": "Should fail URL check.",
            "poster_url": "javascript:alert(1)",
        },
    )
    assert bad_url.status_code == 422

    movie_res = client.post(
        "/api/admin/movies",
        headers=admin_headers,
        json={
            "title": "Glass Harbor",
            "genre": "Mystery",
            "language": "English",
            "duration_mins": 118,
            "rating": 8.1,
            "certificate": "UA",
            "synopsis": "A lighthouse keeper tracks a vanished cargo ship.",
            "poster_color": "#2f6f4e",
        },
    )
    assert movie_res.status_code == 201
    movie_id = movie_res.json()["movie"]["id"]

    # Duplicate slug returns 409.
    dup = client.post(
        "/api/admin/movies",
        headers=admin_headers,
        json={
            "title": "Glass Harbor",
            "genre": "Mystery",
            "language": "English",
            "duration_mins": 118,
            "synopsis": "Duplicate test.",
        },
    )
    assert dup.status_code == 409

    future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    show_res = client.post(
        "/api/admin/showtimes",
        headers=admin_headers,
        json={
            "movie_id": movie_id,
            "screen": "Audi 4",
            "format": "IMAX",
            "starts_at": future,
            "price": 300,
            "rows": 4,
            "cols": 6,
        },
    )
    assert show_res.status_code == 201
    showtime_id = show_res.json()["showtime"]["id"]

    book_res = client.post(
        "/api/bookings",
        json={
            "showtime_id": showtime_id,
            "seats": ["A1", "A2"],
            "customer_name": "Admin Test",
            "customer_email": "buyer@example.com",
        },
    )
    assert book_res.status_code == 201
    code = book_res.json()["booking"]["booking_code"]

    # Cannot delete movie or showtime with confirmed bookings.
    assert client.delete(f"/api/admin/movies/{movie_id}", headers=admin_headers).status_code == 409
    assert (
        client.delete(f"/api/admin/showtimes/{showtime_id}", headers=admin_headers).status_code
        == 409
    )

    overview = client.get("/api/admin/overview", headers=admin_headers).json()
    assert overview["stats"]["tickets_sold"] == 2
    assert overview["stats"]["total_revenue"] == 600.0

    # Admin can cancel booking; then showtime and movie can be deleted cleanly.
    assert (
        client.post(f"/api/bookings/{code}/cancel", headers=admin_headers, json={}).status_code
        == 200
    )
    assert (
        client.delete(f"/api/admin/showtimes/{showtime_id}", headers=admin_headers).status_code
        == 200
    )
    assert client.delete(f"/api/admin/movies/{movie_id}", headers=admin_headers).status_code == 200


def test_admin_unavailable_when_key_unconfigured(db: Database[dict[str, Any]]) -> None:
    app = create_app(
        settings=Settings(admin_api_key="", serve_frontend=False),
        db_override=db,
    )
    with TestClient(app) as unconfigured_client:
        res = unconfigured_client.get("/api/admin/overview", headers={"X-Admin-Key": "anything"})
        assert res.status_code == 503
