# CineBook — 3-Tier Movie Ticket Booking App

A compact 3-tier fullstack Python web application for practicing build tools, Docker, CI/CD, and Kubernetes deployment (`pyproject.toml`, `uv`, `hatchling`, `build`, `ruff`, `pytest`, `Docker Compose`, `Nginx`, `GitHub Actions`, `GHCR`, `Kustomize`).

## Architecture

- **Tier 1 (Presentation):** `frontend/` — static HTML/CSS/JS SPA served by unprivileged Nginx (`nginxinc/nginx-unprivileged:1.27-alpine`, UID `101`, port `8080`), reverse-proxying `/api/*` via `${API_UPSTREAM}`.
- **Tier 2 (Application):** `src/cinebook/` — FastAPI REST API + Pydantic v2 + Uvicorn (`Dockerfile` installs locked deps from `uv.lock`, builds a PEP 517 wheel, runs as numeric UID `10001`).
- **Tier 3 (Data):** MongoDB 7 (`movies`, `showtimes`, `bookings` collections with indexes, atomic seat reservation, and concurrency-safe `cinebook-seed`).

See [python__project_architecture.txt](python__project_architecture.txt) for the full architecture and CI/CD diagram.

## Quick Start (3-Tier Docker Compose)

```bash
cp .env.example .env
# Edit ADMIN_API_KEY before any shared deployment
docker compose up --build -d --wait
```

Networks are isolated: `web` only reaches `api` (`frontend` network), and only `api` reaches `mongo` (`backend` network).

- Web UI: `http://localhost:8080`
- Probes: `http://localhost:8080/healthz`, `http://localhost:8080/api/health`, `http://localhost:8080/api/ready`
- OpenAPI docs: `http://localhost:8080/api/docs`

## CI/CD Pipeline (GitHub Actions)

[.github/workflows/ci.yml](.github/workflows/ci.yml) runs three gated jobs:

1. **`verify`:** `uv sync --frozen`, `ruff check`, `ruff format --check`, `pytest` against live `mongo:7`, `node --check frontend/app.js`, `python -m build`, and isolated wheel smoke test.
2. **`containers-and-k8s`:** `docker compose config --quiet`, boots the full 3-tier Compose stack and smoke-tests `/healthz`, `/api/health`, `/api/ready`, `/api/movies`, and `/api/admin/overview` (`401`), tears down cleanly, then validates `k8s/` with `kubectl kustomize` + `kubeconform`.
3. **`publish` (CD on `main`, `v*` tags, or manual trigger):** builds and pushes `ghcr.io/<owner>/cinebook-api` and `ghcr.io/<owner>/cinebook-web` with layer caching and least-privilege `packages: write` permission.

> If your GHCR package is private, create an `imagePullSecret` in K8s (or switch package visibility to public on GitHub).

## Kubernetes Deployment (`k8s/`)

Manifests use plain Kustomize (`k8s/kustomization.yaml`) with non-root `securityContext`, `readOnlyRootFilesystem` on the API/seed pods, probes, resource limits, StatefulSet PVC for MongoDB, NetworkPolicies, and an optional Ingress:

```bash
# 1. Create namespace + deploy config, Mongo StatefulSet, API, Web, NetworkPolicy, Ingress
kubectl apply -f k8s/namespace.yaml
kubectl -n cinebook create secret generic cinebook-secret \
  --from-literal=MONGO_URI="mongodb://cinebook-mongo:27017" \
  --from-literal=ADMIN_API_KEY="$(openssl rand -hex 24)"
kubectl apply -k k8s

# 2. Seed sample movies and showtimes once (safe to re-run; idempotent)
kubectl -n cinebook delete job cinebook-seed --ignore-not-found
kubectl apply -f k8s/seed-job.yaml
kubectl -n cinebook wait --for=condition=complete job/cinebook-seed --timeout=120s

# 3. Access locally without Ingress
kubectl -n cinebook port-forward svc/cinebook-web 8080:80
```

Using local images in **Kind** or **Minikube** before pushing to GHCR? Override tags with `kustomize edit set image` (or edit `image:` in `k8s/api.yaml`, `k8s/web.yaml`, `k8s/seed-job.yaml`).

Common DevOps practice commands:

```bash
kubectl -n cinebook rollout status deploy/cinebook-api
kubectl -n cinebook rollout undo deploy/cinebook-api
kubectl -n cinebook get pods,svc,pvc,netpol
kubectl delete -k k8s --ignore-not-found
```

## Build Tool Practice (Local with `uv`)

```bash
uv sync --extra dev          # Install runtime + dev dependencies from uv.lock
uv run ruff check src tests  # Lint
uv run ruff format --check src tests
uv run pytest -v             # Uses mongomock unless TEST_MONGO_URI is set
uv run python -m build       # Build dist/cinebook-0.1.0-py3-none-any.whl and .tar.gz
```

On Windows PowerShell without `make`, use `.\scripts\tasks.ps1`:

```powershell
.\scripts\tasks.ps1 install
.\scripts\tasks.ps1 lint
.\scripts\tasks.ps1 test
.\scripts\tasks.ps1 build
.\scripts\tasks.ps1 k8s-render
```

## Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `MONGO_URI` | `mongodb://localhost:27017` | MongoDB connection string |
| `MONGO_DB` | `cinebook` | Database name |
| `ADMIN_API_KEY` | *(empty — admin routes return 503 until set)* | Secret checked via `X-Admin-Key` header |
| `CORS_ORIGINS` | `http://localhost:8080,http://127.0.0.1:8080` | Comma-separated allowed browser origins |
| `SERVE_FRONTEND` | `1` (`0` in Docker/K8s API) | Serve static UI directly from FastAPI |
| `AUTO_SEED` | `0` (`1` in Compose, `0` in K8s) | Seed sample data on startup if DB is empty |
| `API_UPSTREAM` | `http://api:8000` (`http://cinebook-api:8000` in K8s) | Nginx `/api/` upstream URL |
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
