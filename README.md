# CineBook — 3-Tier Movie Ticket Booking App

A compact 3-tier fullstack Python web application for practicing deployment with modern Python build tools (`pyproject.toml`, `uv`, `hatchling`, `build`, `ruff`, `pytest`, `Docker`, `Nginx`, `GitHub Actions`).

## Architecture

- **Tier 1 (Presentation):** `frontend/` — static HTML/CSS/JS SPA served by Nginx (`frontend/Dockerfile`, `frontend/nginx.conf`), reverse-proxying `/api/*` to Tier 2.
- **Tier 2 (Application):** `src/cinebook/` — FastAPI REST API + Pydantic v2 validation + Uvicorn (`Dockerfile` builds a PEP 517 wheel and runs as a non-root user).
- **Tier 3 (Data):** MongoDB 7 (`movies`, `showtimes`, `bookings` collections with unique/compound indexes and atomic seat reservation).

See [python__project_architecture.txt](python__project_architecture.txt) for the ASCII architecture diagram.

## Quick Start (3-Tier Docker Compose)

```bash
cp .env.example .env
# Edit ADMIN_API_KEY before any shared deployment
docker compose up --build -d
```

- Web UI: `http://localhost:8080`
- API health / readiness: `http://localhost:8080/api/health` and `http://localhost:8080/api/ready`
- OpenAPI docs: `http://localhost:8080/api/docs` (or `http://127.0.0.1:8000/api/docs` in standalone mode)

## Build Tool Practice (Local with `uv`)

```bash
uv sync --extra dev          # Install runtime + dev dependencies from uv.lock
uv run ruff check src tests  # Lint source and tests
uv run pytest -v             # Run API & DB tests (uses mongomock unless TEST_MONGO_URI is set)
uv run python -m build       # Build dist/cinebook-0.1.0-py3-none-any.whl and .tar.gz
```

On Windows PowerShell without `make`, use `.\scripts\tasks.ps1`:

```powershell
.\scripts\tasks.ps1 install
.\scripts\tasks.ps1 lint
.\scripts\tasks.ps1 test
.\scripts\tasks.ps1 build
```

## Running Locally Without Docker

Start MongoDB locally (or point `MONGO_URI` at MongoDB Atlas / a container), then:

```bash
cp .env.example .env
uv run cinebook-seed   # Idempotently seeds sample movies and upcoming showtimes
uv run cinebook        # Serves API + bundled frontend at http://127.0.0.1:8000
```

## Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `MONGO_URI` | `mongodb://localhost:27017` | MongoDB connection string |
| `MONGO_DB` | `cinebook` | Database name |
| `ADMIN_API_KEY` | *(empty — admin routes return 503 until set)* | Secret checked via `X-Admin-Key` header |
| `CORS_ORIGINS` | `http://localhost:8080,http://127.0.0.1:8080` | Comma-separated allowed browser origins |
| `SERVE_FRONTEND` | `1` (`0` in Docker API image) | Serve static UI directly from FastAPI |
| `AUTO_SEED` | `0` (`1` in Docker Compose) | Seed sample data on startup if DB is empty |
| `HOST` / `PORT` | `0.0.0.0` / `8000` | Uvicorn bind address |
| `TEST_MONGO_URI` | *(unset — uses `mongomock`)* | Run `pytest` against a live MongoDB server |

## API Overview

- `GET /api/health` — liveness probe
- `GET /api/ready` — readiness probe (pings MongoDB, `503` when unreachable)
- `GET /api/movies?q=&genre=&language=` — list/filter movies with next upcoming showtime
- `GET /api/movies/{movie_id}` — movie details + showtimes
- `GET /api/showtimes/{showtime_id}` — fresh seat availability for a showtime
- `POST /api/bookings` — atomically reserve seats and compute total server-side
- `GET /api/bookings/{booking_code}` — retrieve booking by code
- `GET /api/bookings?email=...` — list bookings for an email
- `POST /api/bookings/{booking_code}/cancel` — cancel (requires matching `customer_email` or `X-Admin-Key`) and release seats
- `GET /api/admin/overview` — stats, movies, showtimes, and bookings *(requires `X-Admin-Key`)*
- `POST /api/admin/movies`, `DELETE /api/admin/movies/{movie_id}` *(requires `X-Admin-Key`)*
- `POST /api/admin/showtimes`, `DELETE /api/admin/showtimes/{showtime_id}` *(requires `X-Admin-Key`)*
