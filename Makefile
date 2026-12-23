.PHONY: install lint format test build seed run docker-up docker-down clean

install:
	uv sync --extra dev

lint:
	uv run ruff check src tests

format:
	uv run ruff format src tests

test:
	uv run pytest -v

build:
	uv run python -m build

seed:
	uv run cinebook-seed

run:
	uv run cinebook

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down

clean:
	rm -rf dist build *.egg-info .pytest_cache .ruff_cache
