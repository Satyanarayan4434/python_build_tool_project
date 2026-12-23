.PHONY: install lint format test build seed run docker-up docker-down k8s-render k8s-apply k8s-seed k8s-delete clean

install:
	uv sync --extra dev

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests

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
	docker compose up --build -d --wait

docker-down:
	docker compose down

k8s-render:
	kubectl kustomize k8s

k8s-apply:
	kubectl apply -k k8s

k8s-seed:
	kubectl -n cinebook delete job cinebook-seed --ignore-not-found
	kubectl apply -f k8s/seed-job.yaml

k8s-delete:
	kubectl delete -k k8s --ignore-not-found

clean:
	rm -rf dist build *.egg-info .pytest_cache .ruff_cache
