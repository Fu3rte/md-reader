"""Redis client wrapper for caching and deduplication.

Provides FastAPI-compatible dependency injection via ``get_redis()``,
plus convenience helpers for HTML caching, MD5-based deduplication,
and conversion progress tracking.
"""
import os
from collections.abc import AsyncGenerator
from typing import Any

from redis.asyncio import Redis

REDIS_URL: str = os.environ.get("REDIS_URL", "redis://localhost:6379")

# TTLs expressed in seconds
CACHE_HTML_TTL = 60 * 60 * 24          # 24 hours
MD5_DEDUP_TTL = 60 * 60 * 24 * 7       # 7 days


# ── Connection lifecycle ───────────────────────────────────────────


async def get_redis() -> AsyncGenerator[Redis, None]:
    """FastAPI dependency that yields a connected Redis client.

    Usage::

        @router.get("/…")
        async def endpoint(redis: Redis = Depends(get_redis)):
            …
    """
    r = Redis.from_url(REDIS_URL, decode_responses=True)
    try:
        yield r
    finally:
        await r.aclose()


# ── HTML cache ─────────────────────────────────────────────────────


async def cache_html(redis: Redis, document_id: str, html: str) -> None:
    """Store converted HTML with a 24-hour TTL.

    The key is namespaced as ``html:{document_id}``.
    """
    await redis.set(f"html:{document_id}", html, ex=CACHE_HTML_TTL)


async def get_cached_html(redis: Redis, document_id: str) -> str | None:
    """Retrieve cached HTML, or *None* when missing or expired."""
    return await redis.get(f"html:{document_id}")


# ── MD5-based deduplication ────────────────────────────────────────


async def get_md5_dedup(redis: Redis, md5_hash: str) -> str | None:
    """Check whether content with *md5_hash* was already uploaded.

    Returns the existing ``document_id`` (as a string) if a match is
    found, otherwise *None*.
    """
    return await redis.get(f"md5:{md5_hash}")


async def set_md5_dedup(redis: Redis, md5_hash: str, document_id: str) -> None:
    """Persist an MD5 → document_id mapping with a 7-day TTL."""
    await redis.set(f"md5:{md5_hash}", document_id, ex=MD5_DEDUP_TTL)


# ── Progress tracking ──────────────────────────────────────────────


async def set_progress(
    redis: Redis,
    document_id: str,
    current: int,
    total: int,
    status: str,
) -> None:
    """Store conversion progress as a Redis hash.

    The hash fields are ``current``, ``total``, and ``status``.
    """
    mapping: dict[str, Any] = {
        "current": str(current),
        "total": str(total),
        "status": status,
    }
    await redis.hset(f"progress:{document_id}", mapping=mapping)


async def get_progress(redis: Redis, document_id: str) -> dict | None:
    """Retrieve conversion progress as a dict.

    Returns ``{"current": int, "total": int, "status": str}`` or
    *None* when no progress entry exists.
    """
    result: dict[str, str] = await redis.hgetall(f"progress:{document_id}")
    if not result:
        return None
    return {
        "current": int(result.get("current", 0)),
        "total": int(result.get("total", 0)),
        "status": result.get("status", "unknown"),
    }
