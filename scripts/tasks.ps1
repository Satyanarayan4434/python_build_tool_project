param(
    [Parameter(Position = 0)]
    [ValidateSet("install", "lint", "test", "build", "seed", "run", "docker-up", "docker-down", "k8s-render", "k8s-apply", "k8s-seed", "k8s-delete", "clean")]
    [string]$Task = "test"
)

$ErrorActionPreference = "Stop"

switch ($Task) {
    "install"     { uv sync --extra dev }
    "lint"        { uv run ruff check src tests; uv run ruff format --check src tests }
    "test"        { uv run pytest -v }
    "build"       { uv run python -m build }
    "seed"        { uv run cinebook-seed }
    "run"         { uv run cinebook }
    "docker-up"   { docker compose up --build -d --wait }
    "docker-down" { docker compose down }
    "k8s-render"  { kubectl kustomize k8s }
    "k8s-apply"   { kubectl apply -k k8s }
    "k8s-seed" {
        kubectl -n cinebook delete job cinebook-seed --ignore-not-found
        kubectl apply -f k8s/seed-job.yaml
    }
    "k8s-delete"  { kubectl delete -k k8s --ignore-not-found }
    "clean" {
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue dist, build, .pytest_cache, .ruff_cache
        Get-ChildItem -Filter "*.egg-info" -Directory -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    }
}
