"""Response cache in Redis for the two GET endpoints the map asks most often.

- GET /api/devices: every open page asks every 10 seconds; kept 5 seconds.
- GET /api/devices/{device_id}/readings/hourly: groups up to 7 days of
  readings; kept 60 seconds (the chart refreshes once a minute anyway).

A cached answer can be up to that many seconds old. Any change to locations
or devices clears the whole cache, so the admin view sees it at once.
If Redis does not answer, the request goes to the database as usual
(X-Cache: BYPASS), so the API keeps working without the cache.
"""

import logging
from collections import Counter

import redis.asyncio
from fastapi import FastAPI, Request, Response
from starlette.routing import Match

logger = logging.getLogger(__name__)

PREFIX = "noise:cache:"
# Route template -> seconds an answer stays in the cache.
CACHED_ROUTES = {
    "/api/devices": 5,
    "/api/devices/{device_id}/readings/hourly": 60,
}
# A successful change under these paths clears the cache.
CLEARED_BY = ("/api/locations", "/api/devices")


def matching_route(application: FastAPI, request: Request) -> str | None:
    """Template of the GET route this request goes to, if it is cached."""
    for route in application.routes:
        if getattr(route, "path", None) not in CACHED_ROUTES:
            continue
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            return route.path
    return None


def setup_cache(application: FastAPI, client) -> None:
    """client: a redis.asyncio.Redis, or None to run without a cache."""
    # Hits, misses and errors for /metrics (app/metrics.py).
    application.state.cache_stats = Counter()
    if client is None:
        return
    stats = application.state.cache_stats

    async def clear() -> None:
        keys = [key async for key in client.scan_iter(match=PREFIX + "*")]
        if keys:
            await client.delete(*keys)

    @application.middleware("http")
    async def cache_responses(request: Request, call_next):
        if request.method != "GET":
            response = await call_next(request)
            if response.status_code < 400 and request.url.path.startswith(CLEARED_BY):
                try:
                    await clear()
                except Exception:
                    stats["error"] += 1
                    logger.warning("Could not clear the Redis cache", exc_info=True)
            return response

        route = matching_route(application, request)
        if route is None:
            return await call_next(request)

        key = PREFIX + request.url.path + "?" + request.url.query
        try:
            cached = await client.get(key)
        except Exception:
            stats["error"] += 1
            logger.warning("Redis is not answering, skipping the cache", exc_info=True)
            response = await call_next(request)
            response.headers["X-Cache"] = "BYPASS"
            return response

        if cached is not None:
            stats["hit"] += 1
            return Response(cached, media_type="application/json", headers={"X-Cache": "HIT"})

        stats["miss"] += 1
        response = await call_next(request)
        if response.status_code != 200:
            return response
        body = b"".join([chunk async for chunk in response.body_iterator])
        try:
            await client.set(key, body, ex=CACHED_ROUTES[route])
        except Exception:
            stats["error"] += 1
            logger.warning("Could not save to the Redis cache", exc_info=True)
        headers = dict(response.headers)
        headers.pop("content-length", None)
        headers["X-Cache"] = "MISS"
        return Response(body, status_code=200, headers=headers, media_type="application/json")


def redis_client(url: str):
    """Redis client for REDIS_URL, or None (no cache) when it is empty."""
    if not url:
        return None
    # Short timeouts: a slow Redis must not make the API slow.
    return redis.asyncio.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
