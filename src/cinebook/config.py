"""Environment-driven configuration for CineBook."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "cinebook"
    admin_api_key: str = "change-me-admin-key"
    cors_origins: tuple[str, ...] = ("http://localhost:8080", "http://127.0.0.1:8080")
    serve_frontend: bool = True
    auto_seed: bool = False
    host: str = "0.0.0.0"
    port: int = 8000

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv()
        raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:8080,http://127.0.0.1:8080")
        origins = tuple(item.strip() for item in raw_origins.split(",") if item.strip())
        return cls(
            mongo_uri=os.getenv("MONGO_URI", "mongodb://localhost:27017"),
            mongo_db=os.getenv("MONGO_DB", "cinebook"),
            admin_api_key=os.getenv("ADMIN_API_KEY", ""),
            cors_origins=origins,
            serve_frontend=os.getenv("SERVE_FRONTEND", "1").lower() in {"1", "true", "yes"},
            auto_seed=os.getenv("AUTO_SEED", "0").lower() in {"1", "true", "yes"},
            host=os.getenv("HOST", "0.0.0.0"),
            port=int(os.getenv("PORT", "8000")),
        )
