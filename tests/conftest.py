"""Pytest fixtures supporting both live MongoDB (TEST_MONGO_URI) and mongomock."""

from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from typing import Any

import mongomock
import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient
from pymongo.database import Database

from cinebook.app import create_app
from cinebook.config import Settings
from cinebook.seed import seed_database

TEST_ADMIN_KEY = "test-admin-secret"


@pytest.fixture()
def db() -> Generator[Database[dict[str, Any]], None, None]:
    mongo_uri = os.getenv("TEST_MONGO_URI")
    db_name = f"cinebook_test_{uuid.uuid4().hex[:8]}"
    if mongo_uri:
        client: Any = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000, tz_aware=True)
        database = client[db_name]
        try:
            yield database
        finally:
            client.drop_database(db_name)
            client.close()
    else:
        client = mongomock.MongoClient()
        try:
            yield client[db_name]
        finally:
            client.close()


@pytest.fixture()
def client(db: Database[dict[str, Any]]) -> Generator[TestClient, None, None]:
    seed_database(db)
    settings = Settings(
        mongo_uri="mongodb://unused",
        mongo_db="cinebook_test",
        admin_api_key=TEST_ADMIN_KEY,
        cors_origins=("http://localhost:8080",),
        serve_frontend=True,
    )
    app = create_app(settings=settings, db_override=db)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def admin_headers() -> dict[str, str]:
    return {"X-Admin-Key": TEST_ADMIN_KEY}
