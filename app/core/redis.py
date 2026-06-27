import json
import logging
import time
from typing import Any, Dict, List, Optional, Union

logger = logging.getLogger(__name__)

_redis_client = None

async def get_redis():
    global _redis_client
    if _redis_client is not None:
        return _redis_client
    try:
        import redis.asyncio as aioredis
        from app.core.config import settings
        _redis_client = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        await _redis_client.ping()
        logger.info("Redis connected")
    except Exception as e:
        logger.warning(f"Redis not available, running without cache: {e}")
        _redis_client = None
    return _redis_client


async def set_key(
    key: str,
    value: Union[str, bytes, Dict[str, Any], List[Any]],
    ttl: Optional[int] = None,
) -> bool:
    client = await get_redis()
    if client is None:
        return False
    try:
        if isinstance(value, (dict, list)):
            value = json.dumps(value, default=str)
        return await client.set(key, value, ex=ttl)
    except Exception:
        return False


async def get_key(key: str) -> Optional[str]:
    client = await get_redis()
    if client is None:
        return None
    try:
        return await client.get(key)
    except Exception:
        return None


async def get_json(key: str) -> Optional[Union[Dict[str, Any], List[Any]]]:
    value = await get_key(key)
    if value is None:
        return None
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return None


async def delete_key(key: str) -> int:
    client = await get_redis()
    if client is None:
        return 0
    try:
        return await client.delete(key)
    except Exception:
        return 0


async def key_exists(key: str) -> bool:
    client = await get_redis()
    if client is None:
        return False
    try:
        return await client.exists(key) > 0
    except Exception:
        return False


async def set_expiry(key: str, ttl: int) -> bool:
    client = await get_redis()
    if client is None:
        return False
    try:
        return await client.expire(key, ttl)
    except Exception:
        return False


async def check_rate_limit(
    identifier: str,
    max_requests: int = 30,
    window_seconds: int = 60,
) -> Dict[str, Any]:
    client = await get_redis()
    if client is None:
        return {"allowed": True, "remaining": max_requests, "reset_at": 0}
    try:
        now = int(time.time())
        window_start = now - window_seconds
        key = f"ratelimit:{identifier}:{window_start // window_seconds}"
        current = await client.get(key)
        if current is None:
            await client.set(key, 1, ex=window_seconds)
            count = 1
        else:
            count = await client.incr(key)
        remaining = max(0, max_requests - count)
        reset_time = ((window_start // window_seconds) + 1) * window_seconds
        return {"allowed": count <= max_requests, "remaining": remaining, "reset_at": reset_time}
    except Exception:
        return {"allowed": True, "remaining": max_requests, "reset_at": 0}


async def store_parsed_entry(
    entry_id: str,
    operations: List[Dict[str, Any]],
    warnings: List[str],
    ttl: int = 3600,
) -> None:
    data = {"operations": operations, "warnings": warnings, "created_at": time.time()}
    await set_key(f"parsed_entry:{entry_id}", data, ttl=ttl)


async def get_parsed_entry(entry_id: str) -> Optional[Dict[str, Any]]:
    return await get_json(f"parsed_entry:{entry_id}")


async def delete_parsed_entry(entry_id: str) -> None:
    await delete_key(f"parsed_entry:{entry_id}")


async def close_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        try:
            await _redis_client.aclose()
        except Exception:
            pass
        _redis_client = None
