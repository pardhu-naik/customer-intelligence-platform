"""Application configuration loaded from environment variables and optional .env file."""

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(env_path: Path) -> None:
    """Populate os.environ with KEY=VALUE entries from a .env file without overriding."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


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

    @property
    def dsn(self) -> str:
        """Return a psycopg connection keyword DSN string."""
        return (
            f"host={self.db_host} port={self.db_port} "
            f"dbname={self.db_name} user={self.db_user} password={self.db_password}"
        )


def get_settings(env_path: Path | None = None) -> Settings:
    """Load settings from the given .env file (defaulting to repo root) and environment."""
    _load_dotenv(env_path or (REPO_ROOT / ".env"))
    return Settings(
        db_host=os.environ.get("DB_HOST", "localhost"),
        db_port=int(os.environ.get("DB_PORT", "5432")),
        db_user=os.environ.get("DB_USER", "postgres"),
        db_password=os.environ.get("DB_PASSWORD", "change_me"),
        db_name=os.environ.get("DB_NAME", "customer_intelligence"),
        data_raw_dir=Path(os.environ.get("DATA_RAW_DIR", str(REPO_ROOT / "data" / "raw"))),
        data_processed_dir=Path(
            os.environ.get("DATA_PROCESSED_DIR", str(REPO_ROOT / "data" / "processed"))
        ),
        model_path=Path(
            os.environ.get("MODEL_PATH", str(REPO_ROOT / "models" / "late_delivery_model.joblib"))
        ),
        api_url=os.environ.get("API_URL", "http://localhost:8000"),
    )
