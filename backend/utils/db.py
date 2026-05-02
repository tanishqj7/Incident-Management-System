"""
Database connection management.
- PostgreSQL via SQLAlchemy async
- MongoDB via motor (async driver)
- Redis via aioredis
"""
import asyncio
import logging
from typing import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.exc import OperationalError
from motor.motor_asyncio import AsyncIOMotorClient
import redis.asyncio as aioredis

from backend.utils.config import settings

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# PostgreSQL
# ─────────────────────────────────────────────
engine = create_async_engine(
    settings.POSTGRES_DSN,
    pool_size=20,
    max_overflow=40,
    pool_pre_ping=True,
    pool_recycle=3600,
    echo=False,
)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def get_db_with_retry(max_retries: int = 3, backoff: float = 0.5) -> AsyncGenerator[AsyncSession, None]:
    """Session factory with exponential-backoff retry for transient DB failures."""
    for attempt in range(max_retries):
        try:
            async with AsyncSessionLocal() as session:
                yield session
                return
        except OperationalError as e:
            if attempt < max_retries - 1:
                wait = backoff * (2 ** attempt)
                logger.warning(f"DB connection failed (attempt {attempt+1}/{max_retries}). Retrying in {wait}s… Error: {e}")
                await asyncio.sleep(wait)
            else:
                logger.error(f"DB connection failed after {max_retries} attempts.")
                raise


# ─────────────────────────────────────────────
# MongoDB
# ─────────────────────────────────────────────
_mongo_client: AsyncIOMotorClient | None = None


def get_mongo_client() -> AsyncIOMotorClient:
    global _mongo_client
    if _mongo_client is None:
        _mongo_client = AsyncIOMotorClient(
            settings.MONGO_URI,
            serverSelectionTimeoutMS=5000,
            maxPoolSize=50,
        )
    return _mongo_client


def get_signals_collection():
    client = get_mongo_client()
    return client[settings.MONGO_DB]["signals"]


# ─────────────────────────────────────────────
# Redis
# ─────────────────────────────────────────────
_redis_client: aioredis.Redis | None = None


async def get_redis() -> aioredis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            max_connections=100,
        )
    return _redis_client


async def close_connections():
    """Gracefully close all DB connections on shutdown."""
    global _mongo_client, _redis_client
    if _mongo_client:
        _mongo_client.close()
    if _redis_client:
        await _redis_client.aclose()
    await engine.dispose()
    logger.info("All database connections closed.")
