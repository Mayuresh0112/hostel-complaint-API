from functools import lru_cache
from pathlib import Path
from typing import Optional

import certifi
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_BUNDLED_CA = BASE_DIR / "certs" / "isrgrootx1.pem"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Hostel Complaint Management API"
    app_version: str = "1.0.0"
    environment: str = "production"
    debug: bool = False
    log_level: str = "INFO"

    # TiDB Cloud / MySQL Database
    db_host: str
    db_port: int = 4000
    db_user: str
    db_password: str
    db_name: str = "hostel_management"
    db_ssl_ca: Optional[str] = None
    db_pool_min_cached: int = 1
    db_pool_max_cached: int = 5
    db_pool_max_connections: int = 10
    db_connect_timeout: int = 10

    # CORS (comma-separated origins, or "*")
    allowed_origins: str = "*"

    # Automatic cleanup of old complaints
    auto_delete_enabled: bool = True
    complaint_retention_days: int = Field(default=2, ge=1)
    cleanup_interval_minutes: int = Field(default=60, ge=1)
    auto_delete_only_resolved: bool = False

    @property
    def allowed_origins_list(self) -> list[str]:
        raw = self.allowed_origins.strip()
        if not raw or raw == "*":
            return ["*"]
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    def resolve_ssl_ca(self) -> str:
        """Resolve TLS CA certificate path for local Windows and cloud Linux hosts."""
        if self.db_ssl_ca:
            ca_path = Path(self.db_ssl_ca)
            if ca_path.is_file():
                return str(ca_path)
            raise FileNotFoundError(
                f"Configured DB_SSL_CA file not found: {self.db_ssl_ca}"
            )
        if DEFAULT_BUNDLED_CA.is_file():
            return str(DEFAULT_BUNDLED_CA)
        return certifi.where()


@lru_cache
def get_settings() -> Settings:
    return Settings()
