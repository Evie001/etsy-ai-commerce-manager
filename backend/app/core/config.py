"""Process configuration. Only infrastructure lives here; business settings live in the database."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEV_SECRET = "dev-only-insecure-secret-change-me"  # noqa: S105


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
                                      env_prefix="ACM_", extra="ignore")
    environment: str = "development"  # development | test | production
    database_url: str = "postgresql+psycopg://acm:acm_dev@127.0.0.1:5433/acm"
    secret_key: str = DEV_SECRET
    encryption_key: str = ""  # urlsafe base64 Fernet key(s), comma separated for rotation
    redis_url: str = "redis://localhost:6379/0"
    job_backend: str = "inline"  # inline | celery
    run_scheduler: bool = True
    session_hours: int = 12
    cookie_secure: bool = False
    storage_backend: str = "local"  # local | s3
    storage_path: Path = Field(default=BACKEND_DIR / "var" / "storage")
    s3_bucket: str = ""
    s3_endpoint_url: str = ""
    s3_region: str = "us-east-1"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    max_upload_mb: int = 40
    # Hard safety latch. Nothing outside this process can be modified unless this is true
    # AND live mode is enabled in Settings. See services/guard.py.
    allow_live_actions: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    rate_limit_per_minute: int = 600
    login_rate_limit_per_minute: int = 8

    @model_validator(mode="after")
    def _prod_checks(self):
        if self.environment == "production":
            if self.secret_key == DEV_SECRET or len(self.secret_key) < 32:
                raise ValueError("ACM_SECRET_KEY must be set to at least 32 random characters in production")
            if not self.encryption_key:
                raise ValueError("ACM_ENCRYPTION_KEY must be set in production")
            if not self.cookie_secure:
                raise ValueError("ACM_COOKIE_SECURE must be true in production")
        return self


@lru_cache
def get_config() -> Config:
    return Config()
