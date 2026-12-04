"""Application settings, loaded from environment variables / .env via pydantic-settings."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- app ---
    app_name: str = "Network Telemetry & Fault Detection Engine"
    env: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # --- security ---
    secret_key: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    # --- database / broker ---
    database_url: str = "sqlite:///./netmon.db"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # --- monitoring cadence & thresholds ---
    monitor_interval_seconds: int = 60
    cpu_alert_threshold: float = 85.0
    memory_alert_threshold: float = 90.0
    disk_alert_threshold: float = 90.0
    packet_loss_alert_threshold: float = 5.0
    packet_loss_critical_threshold: float = 50.0
    latency_alert_threshold_ms: float = 300.0
    offline_after_missed_checks: int = 3
    ping_count: int = 4
    ping_timeout_seconds: float = 2.0

    # --- SMTP ---
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    alert_email_from: str = "alerts@netmon.local"
    alert_email_to: list[str] = []

    # --- HTTP ---
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:5173"]
    rate_limit_default: str = "100/minute"
    rate_limit_enabled: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
