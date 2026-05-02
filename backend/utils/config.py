"""
Application configuration via environment variables.
Pydantic Settings validates and coerces all values.
"""
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # PostgreSQL
    POSTGRES_DSN: str = "postgresql+asyncpg://ims_user:ims_pass@postgres:5432/ims_db"

    # MongoDB
    MONGO_URI: str = "mongodb://mongo:27017"
    MONGO_DB: str = "ims_signals"

    # Redis
    REDIS_URL: str = "redis://redis:6379/0"

    # App
    APP_ENV: str = "production"
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:8080"

    # Signal ingestion
    SIGNAL_DEBOUNCE_WINDOW_SECS: int = 10
    RATE_LIMIT_SIGNALS_PER_MINUTE: int = 60000  # 1000/sec burst capacity
    SIGNAL_QUEUE_MAX_SIZE: int = 50000

    # Redis key prefixes
    DEBOUNCE_KEY_PREFIX: str = "debounce:"
    LOCK_KEY_PREFIX: str = "lock:incident:"
    CACHE_KEY_INCIDENTS: str = "cache:incidents"
    CACHE_TTL_SECS: int = 10

    # Observability
    METRICS_INTERVAL_SECS: int = 5

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
