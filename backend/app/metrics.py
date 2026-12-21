"""Prometheus metrics at GET /metrics (scraped by the prometheus service).

HTTP traffic is counted in this process, so each backend replica reports its
own requests and Prometheus adds them up. Sensor values are read from the
database on every scrape, so all replicas report the same ones.
"""

import time
from datetime import datetime, timezone

from fastapi import FastAPI, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily
from sqlalchemy import func, select
from starlette.routing import Match
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.events import as_utc
from app.models import Device, Event, Reading


class DatabaseCollector:
    """Sensors online and offline, their latest level and open events."""

    def __init__(self, application: FastAPI) -> None:
        self.application = application

    def collect(self):
        devices = GaugeMetricFamily(
            "noise_devices", "Sensors by state", labels=["state"]
        )
        level = GaugeMetricFamily(
            "noise_level_db",
            "Latest average noise level of each sensor in dB",
            labels=["device"],
        )
        readings = GaugeMetricFamily("noise_readings_stored", "Readings in the database")
        open_events = GaugeMetricFamily(
            "noise_open_events", "Events that are not acknowledged yet"
        )
        database_up = GaugeMetricFamily(
            "noise_database_up", "1 when the database answered this scrape"
        )
        state = self.application.state
        try:
            with Session(state.engine) as session:
                now = datetime.now(timezone.utc)
                online = 0
                all_devices = session.scalars(select(Device).order_by(Device.id)).all()
                for device in all_devices:
                    seen = device.last_seen_at
                    if (
                        seen is not None
                        and (now - as_utc(seen)).total_seconds()
                        <= state.device_offline_after_seconds
                    ):
                        online += 1
                    latest = session.scalar(
                        select(Reading.db_avg)
                        .where(Reading.device_id == device.id)
                        .order_by(Reading.received_at.desc(), Reading.id.desc())
                        .limit(1)
                    )
                    if latest is not None:
                        level.add_metric([device.name], latest)
                devices.add_metric(["online"], online)
                devices.add_metric(["offline"], len(all_devices) - online)
                readings.add_metric([], session.scalar(select(func.count(Reading.id))))
                open_events.add_metric(
                    [],
                    session.scalar(
                        select(func.count(Event.id)).where(Event.acknowledged.is_(False))
                    ),
                )
            database_up.add_metric([], 1)
        except SQLAlchemyError:
            # No sensor values this time; HTTP metrics still work.
            database_up.add_metric([], 0)
            yield database_up
            return
        yield from (devices, level, readings, open_events, database_up)


class CacheCollector:
    """Redis cache hits, misses and errors of this process (app/cache.py)."""

    def __init__(self, application: FastAPI) -> None:
        self.application = application

    def collect(self):
        requests = CounterMetricFamily(
            "noise_cache_requests", "Cached GET requests by result", labels=["result"]
        )
        stats = getattr(self.application.state, "cache_stats", {})
        for result in ("hit", "miss", "error"):
            requests.add_metric([result], stats.get(result, 0))
        yield requests


def route_template(application: FastAPI, request: Request) -> str:
    """The route template ("/api/devices/{device_id}"), not the real path,
    so every device does not get its own series. A cache hit never reaches
    the router, so the template is looked up here too."""
    route = request.scope.get("route")
    if route is not None:
        return route.path
    for route in application.routes:
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            return route.path
    return "unknown"


def setup_metrics(application: FastAPI) -> None:
    # One registry per app, so tests can create many apps.
    registry = CollectorRegistry()
    requests = Counter(
        "http_requests",
        "HTTP requests by method, route and status",
        ["method", "path", "status"],
        registry=registry,
    )
    duration = Histogram(
        "http_request_duration_seconds",
        "Time to answer an HTTP request",
        ["method", "path"],
        buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
        registry=registry,
    )
    registry.register(DatabaseCollector(application))
    registry.register(CacheCollector(application))

    @application.middleware("http")
    async def count_requests(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        path = route_template(application, request)
        requests.labels(request.method, path, str(response.status_code)).inc()
        duration.labels(request.method, path).observe(time.perf_counter() - started)
        return response

    @application.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)
