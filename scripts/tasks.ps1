param(
    [Parameter(Position = 0)]
    [ValidateSet("install", "lint", "test", "build", "seed", "run", "docker-up", "docker-down", "clean")]
    [string]$Task = "test"
)

$ErrorActionPreference = "Stop"

switch ($Task) {
    "install"     { uv sync --extra dev }
    "lint"        { uv run ruff check src tests }
    "test"        { uv run pytest -v }
    "build"       { uv run python -m build }
    "seed"        { uv run cinebook-seed }
    "run"         { uv run cinebook }
    "docker-up"   { docker compose up --build -d }
    "docker-down" { docker compose down }
    "clean" {
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue dist, build, .pytest_cache, .ruff_cache
        Get-ChildItem -Filter "*.egg-info" -Directory -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    }
}
