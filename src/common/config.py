"""Application configuration loaded from environment variables and optional .env file."""

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(env_path: Path) -> dict[str, str]:
    """Parse KEY=VALUE entries from a .env file without mutating os.environ."""
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


@dataclass(frozen=True)
class Settings:
    """Typed runtime settings shared across ingestion, ML, API, and dashboard."""

    db_host: str
    db_port: int
    db_user: str
    db_password: str
    db_name: str
    data_raw_dir: Path
    data_processed_dir: Path
    model_path: Path
    api_url: str
    cors_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    )

    @property
    def dsn(self) -> str:
        """Return a psycopg connection keyword DSN string."""
        return (
            f"host={self.db_host} port={self.db_port} "
            f"dbname={self.db_name} user={self.db_user} password={self.db_password}"
        )


def get_settings(env_path: Path | None = None) -> Settings:
    """Load settings from the given .env file (defaulting to repo root) and environment."""
    file_values = _load_dotenv(env_path or (REPO_ROOT / ".env"))

    def lookup(key: str, default: str) -> str:
        return os.environ.get(key, file_values.get(key, default))

    raw_cors = lookup(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000",
    )
    cors_origins = tuple(origin.strip() for origin in raw_cors.split(",") if origin.strip())

    return Settings(
        db_host=lookup("DB_HOST", "localhost"),
        db_port=int(lookup("DB_PORT", "5432")),
        db_user=lookup("DB_USER", "postgres"),
        db_password=lookup("DB_PASSWORD", "change_me"),
        db_name=lookup("DB_NAME", "customer_intelligence"),
        data_raw_dir=Path(lookup("DATA_RAW_DIR", str(REPO_ROOT / "data" / "raw"))),
        data_processed_dir=Path(
            lookup("DATA_PROCESSED_DIR", str(REPO_ROOT / "data" / "processed"))
        ),
        model_path=Path(
            lookup("MODEL_PATH", str(REPO_ROOT / "models" / "late_delivery_model.joblib"))
        ),
        api_url=lookup("API_URL", "http://localhost:8000"),
        cors_origins=cors_origins,
    )
