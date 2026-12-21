import asyncio
import hashlib
import logging
import secrets
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal

from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    status,
)
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import ApiSettings, Settings
from app.events import (
    add_online_transition,
    add_threshold_events,
    locked_alert_rule_query,
    locked_device_query,
    scan_offline_devices,
)
from app.database import (
    DatabaseSession,
    check_database,
    create_database_engine,
    create_schema,
)
from app.cache import redis_client, setup_cache
from app.metrics import setup_metrics
from app.models import AlertRule, ChangeHistory, Device, Event, Location, Reading

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: Literal["ok", "error"]
    database: Literal["ok", "unreachable"]


class ErrorResponse(BaseModel):
    detail: str


class LocationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class LocationUpdate(LocationCreate):
    pass


class LocationResponse(BaseModel):
    id: int
    name: str
    lat: float
    lon: float


class DeviceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    location_id: int = Field(gt=0)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class DeviceUpdate(DeviceCreate):
    pass


class DeviceCreated(BaseModel):
    id: int
    name: str
    location_id: int
    key: str


class ReadingResponse(BaseModel):
    measured_at: datetime
    db_avg: float
    db_min: float
    db_max: float


class HourlyReadingResponse(BaseModel):
    hour: datetime
    db_avg: float
    db_min: float
    db_max: float
    count: int


class DeviceResponse(BaseModel):
    id: int
    name: str
    location: LocationResponse
    online: bool
    last_seen_at: datetime | None
    last_reading: ReadingResponse | None


class ReadingCreate(BaseModel):
    measured_at: datetime | None = None
    db_avg: float = Field(ge=0, le=150)
    db_min: float = Field(ge=0, le=150)
    db_max: float = Field(ge=0, le=150)

    @field_validator("measured_at")
    @classmethod
    def measured_at_must_include_offset(
        cls, value: datetime | None
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("measured_at must include a UTC offset")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def levels_must_be_ordered(self) -> "ReadingCreate":
        if not self.db_min <= self.db_avg <= self.db_max:
            raise ValueError("db_min must be <= db_avg <= db_max")
        return self


class AlertRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    device_id: int | None = Field(default=None, gt=0)
    threshold_db: float = Field(ge=0, le=150)
    min_duration_seconds: int = Field(ge=1, le=86400)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class AlertRuleUpdate(AlertRuleCreate):
    pass


class AlertRuleResponse(BaseModel):
    id: int
    name: str
    device_id: int | None
    threshold_db: float
    min_duration_seconds: int
    enabled: bool


class EventResponse(BaseModel):
    id: int
    device_id: int
    alert_rule_id: int | None
    type: str
    started_at: datetime
    description: str
    acknowledged: bool


class EventAcknowledgementUpdate(BaseModel):
    acknowledged: bool


class ChangeHistoryResponse(BaseModel):
    id: int
    resource: Literal["location", "device", "alert_rule"]
    record_id: int
    action: Literal["create", "update", "delete"]
    changed_by: str
    changed_at: datetime
    changes: dict[str, Any]


def alert_rule_response(rule: AlertRule) -> AlertRuleResponse:
    return AlertRuleResponse(
        id=rule.id,
        name=rule.name,
        device_id=rule.device_id,
        threshold_db=rule.threshold_db,
        min_duration_seconds=rule.min_duration_seconds,
        enabled=rule.enabled,
    )


def alert_rule_history_values(rule: AlertRule) -> dict[str, Any]:
    return {
        "name": rule.name,
        "device_id": rule.device_id,
        "threshold_db": rule.threshold_db,
        "min_duration_seconds": rule.min_duration_seconds,
        "enabled": rule.enabled,
    }


def event_response(event: Event) -> EventResponse:
    started_at = event.started_at
    if started_at.tzinfo is None or started_at.utcoffset() is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    else:
        started_at = started_at.astimezone(timezone.utc)
    return EventResponse(
        id=event.id,
        device_id=event.device_id,
        alert_rule_id=event.alert_rule_id,
        type=event.type,
        started_at=started_at,
        description=event.description,
        acknowledged=event.acknowledged,
    )


def add_change_history(
    session: Session,
    resource: Literal["location", "device", "alert_rule"],
    record_id: int,
    action: Literal["create", "update", "delete"],
    changed_by: str | None,
    changes: dict[str, Any],
) -> None:
    actor = (changed_by or "").strip() or "unknown"
    session.add(
        ChangeHistory(
            resource=resource,
            record_id=record_id,
            action=action,
            changed_by=actor,
            changes=changes,
        )
    )


def change_history_response(entry: ChangeHistory) -> ChangeHistoryResponse:
    changed_at = entry.changed_at
    if changed_at.tzinfo is None or changed_at.utcoffset() is None:
        changed_at = changed_at.replace(tzinfo=timezone.utc)
    else:
        changed_at = changed_at.astimezone(timezone.utc)
    return ChangeHistoryResponse(
        id=entry.id,
        resource=entry.resource,
        record_id=entry.record_id,
        action=entry.action,
        changed_by=entry.changed_by,
        changed_at=changed_at,
        changes=entry.changes,
    )


def list_change_history(
    session: Session,
    resource: Literal["location", "device", "alert_rule"],
    record_id: int,
) -> list[ChangeHistoryResponse]:
    entries = session.scalars(
        select(ChangeHistory)
        .where(
            ChangeHistory.resource == resource,
            ChangeHistory.record_id == record_id,
        )
        .order_by(ChangeHistory.changed_at.desc(), ChangeHistory.id.desc())
    ).all()
    return [change_history_response(entry) for entry in entries]


async def monitor_offline_events(application: FastAPI) -> None:
    while True:
        await asyncio.sleep(application.state.event_scan_interval_seconds)
        try:
            await asyncio.to_thread(
                scan_offline_devices,
                application.state.engine,
                application.state.device_offline_after_seconds,
            )
        except SQLAlchemyError:
            logger.exception("Offline event scan failed; the next scan will retry")


def create_app(
    *,
    engine: Engine | None = None,
    api_settings: ApiSettings | None = None,
    cache_client: Any = None,
) -> FastAPI:
    api_settings = api_settings or ApiSettings()
    initialize_schema = engine is None

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.engine = (
            engine if engine is not None else create_database_engine(Settings())
        )
        monitor_task: asyncio.Task[None] | None = None
        try:
            if initialize_schema:
                create_schema(application.state.engine)
            monitor_task = asyncio.create_task(monitor_offline_events(application))
            yield
        finally:
            if monitor_task is not None:
                monitor_task.cancel()
                with suppress(asyncio.CancelledError):
                    await monitor_task
            application.state.engine.dispose()

    application = FastAPI(title="IoT Noise Monitoring API", lifespan=lifespan)
    application.state.device_offline_after_seconds = (
        api_settings.device_offline_after_seconds
    )
    application.state.event_scan_interval_seconds = (
        api_settings.event_scan_interval_seconds
    )
    # Cache first, so the metrics middleware (added last, runs first) counts cache hits too.
    setup_cache(application, cache_client or redis_client(api_settings.redis_url))
    setup_metrics(application)

    @application.exception_handler(RequestValidationError)
    async def request_validation_error(
        _request: Request, exception: RequestValidationError
    ) -> JSONResponse:
        missing_device_key = any(
            error.get("type") == "missing"
            and len(error.get("loc", ())) >= 2
            and str(error["loc"][0]).casefold() == "header"
            and str(error["loc"][-1]).casefold() == "x-device-key"
            for error in exception.errors()
        )
        if missing_device_key:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing device key"},
            )
        return JSONResponse(
            status_code=400,
            content={"detail": "Invalid request data"},
        )

    @application.get(
        "/health",
        response_model=HealthResponse,
        include_in_schema=False,
        responses={
            503: {"model": HealthResponse, "description": "Database unavailable"}
        },
    )
    @application.get(
        "/api/health",
        response_model=HealthResponse,
        responses={
            503: {"model": HealthResponse, "description": "Database unavailable"}
        },
    )
    def health(request: Request, response: Response) -> HealthResponse | JSONResponse:
        try:
            check_database(request.app.state.engine)
        except SQLAlchemyError:
            return JSONResponse(
                status_code=503,
                content={"status": "error", "database": "unreachable"},
                headers={"Cache-Control": "no-store"},
            )
        response.headers["Cache-Control"] = "no-store"
        return HealthResponse(status="ok", database="ok")

    @application.post(
        "/api/locations",
        status_code=201,
        response_model=LocationResponse,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"}
        },
    )
    def create_location(
        payload: LocationCreate,
        session: DatabaseSession,
        changed_by: Annotated[
            str | None, Header(alias="X-Changed-By", max_length=100)
        ] = None,
    ) -> LocationResponse:
        location = Location(**payload.model_dump())
        session.add(location)
        session.flush()
        add_change_history(
            session,
            "location",
            location.id,
            "create",
            changed_by,
            {"new": payload.model_dump()},
        )
        return LocationResponse(
            id=location.id,
            name=location.name,
            lat=location.lat,
            lon=location.lon,
        )

    @application.get("/api/locations", response_model=list[LocationResponse])
    def list_locations(session: DatabaseSession) -> list[LocationResponse]:
        locations = session.scalars(select(Location).order_by(Location.id)).all()
        return [
            LocationResponse(
                id=location.id,
                name=location.name,
                lat=location.lat,
                lon=location.lon,
            )
            for location in locations
        ]

    @application.get(
        "/api/locations/{location_id}",
        response_model=LocationResponse,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Location not found"},
        },
    )
    def get_location(
        location_id: Annotated[int, Path(gt=0)], session: DatabaseSession
    ) -> LocationResponse:
        location = session.get(Location, location_id)
        if location is None:
            raise HTTPException(status_code=404, detail="Location not found")
        return LocationResponse(
            id=location.id,
            name=location.name,
            lat=location.lat,
            lon=location.lon,
        )

    @application.put(
        "/api/locations/{location_id}",
        response_model=LocationResponse,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Location not found"},
        },
    )
    def update_location(
        location_id: Annotated[int, Path(gt=0)],
        payload: LocationUpdate,
        session: DatabaseSession,
        changed_by: Annotated[
            str | None, Header(alias="X-Changed-By", max_length=100)
        ] = None,
    ) -> LocationResponse:
        location = session.get(Location, location_id)
        if location is None:
            raise HTTPException(status_code=404, detail="Location not found")
        old_values = {
            "name": location.name,
            "lat": location.lat,
            "lon": location.lon,
        }
        for field, value in payload.model_dump().items():
            setattr(location, field, value)
        session.flush()
        add_change_history(
            session,
            "location",
            location.id,
            "update",
            changed_by,
            {"old": old_values, "new": payload.model_dump()},
        )
        return LocationResponse(
            id=location.id,
            name=location.name,
            lat=location.lat,
            lon=location.lon,
        )

    @application.delete(
        "/api/locations/{location_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Location not found"},
            409: {"model": ErrorResponse, "description": "Location has devices"},
        },
    )
    def delete_location(
        location_id: Annotated[int, Path(gt=0)],
        session: DatabaseSession,
        changed_by: Annotated[
            str | None, Header(alias="X-Changed-By", max_length=100)
        ] = None,
    ) -> Response:
        location = session.get(Location, location_id)
        if location is None:
            raise HTTPException(status_code=404, detail="Location not found")
        has_devices = session.scalar(
            select(Device.id).where(Device.location_id == location_id).limit(1)
        )
        if has_devices is not None:
            raise HTTPException(status_code=409, detail="Location has devices")
        old_values = {
            "name": location.name,
            "lat": location.lat,
            "lon": location.lon,
        }
        try:
            session.delete(location)
            session.flush()
        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409, detail="Location has devices"
            ) from None
        add_change_history(
            session,
            "location",
            location_id,
            "delete",
            changed_by,
            {"old": old_values},
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @application.get(
        "/api/locations/{location_id}/history",
        response_model=list[ChangeHistoryResponse],
    )
    def list_location_change_history(
        location_id: Annotated[int, Path(gt=0)], session: DatabaseSession
    ) -> list[ChangeHistoryResponse]:
        return list_change_history(session, "location", location_id)

    def as_utc(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def reading_response(reading: Reading) -> ReadingResponse:
        measured_at = as_utc(reading.measured_at)
        assert measured_at is not None
        return ReadingResponse(
            measured_at=measured_at,
            db_avg=reading.db_avg,
            db_min=reading.db_min,
            db_max=reading.db_max,
        )

    def device_response(
        session: Session, device: Device, offline_after_seconds: int
    ) -> DeviceResponse:
        last_seen_at = as_utc(device.last_seen_at)
        online = (
            last_seen_at is not None
            and (datetime.now(timezone.utc) - last_seen_at).total_seconds()
            <= offline_after_seconds
        )
        last_reading = session.scalar(
            select(Reading)
            .where(Reading.device_id == device.id)
            .order_by(Reading.received_at.desc(), Reading.id.desc())
            .limit(1)
        )
        location = device.location
        return DeviceResponse(
            id=device.id,
            name=device.name,
            location=LocationResponse(
                id=location.id,
                name=location.name,
                lat=location.lat,
                lon=location.lon,
            ),
            online=online,
            last_seen_at=last_seen_at,
            last_reading=(
                reading_response(last_reading) if last_reading is not None else None
            ),
        )

    @application.get("/api/devices", response_model=list[DeviceResponse])
    def list_devices(
        request: Request, session: DatabaseSession
    ) -> list[DeviceResponse]:
        devices = session.scalars(select(Device).order_by(Device.id)).all()
        return [
            device_response(
                session, device, request.app.state.device_offline_after_seconds
            )
            for device in devices
        ]

    @application.get(
        "/api/devices/{device_id}",
        response_model=DeviceResponse,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Device not found"},
        },
    )
    def get_device(
        device_id: Annotated[int, Path(gt=0)],
        request: Request,
        session: DatabaseSession,
    ) -> DeviceResponse:
        device = session.get(Device, device_id)
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")
        return device_response(
            session, device, request.app.state.device_offline_after_seconds
        )

    @application.put(
        "/api/devices/{device_id}",
        response_model=DeviceResponse,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Device or location not found"},
        },
    )
    def update_device(
        device_id: Annotated[int, Path(gt=0)],
        payload: DeviceUpdate,
        request: Request,
        session: DatabaseSession,
        changed_by: Annotated[
            str | None, Header(alias="X-Changed-By", max_length=100)
        ] = None,
    ) -> DeviceResponse:
        device = session.get(Device, device_id)
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")
        location = session.get(Location, payload.location_id)
        if location is None:
            raise HTTPException(status_code=404, detail="Location not found")
        old_values = {"name": device.name, "location_id": device.location_id}
        device.name = payload.name
        device.location = location
        session.flush()
        add_change_history(
            session,
            "device",
            device.id,
            "update",
            changed_by,
            {
                "old": old_values,
                "new": {"name": device.name, "location_id": device.location_id},
            },
        )
        return device_response(
            session, device, request.app.state.device_offline_after_seconds
        )

    @application.delete(
        "/api/devices/{device_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Device not found"},
            409: {"model": ErrorResponse, "description": "Device has dependent records"},
        },
    )
    def delete_device(
        device_id: Annotated[int, Path(gt=0)],
        session: DatabaseSession,
        changed_by: Annotated[
            str | None, Header(alias="X-Changed-By", max_length=100)
        ] = None,
    ) -> Response:
        device = session.get(Device, device_id)
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")
        has_readings = session.scalar(
            select(Reading.id).where(Reading.device_id == device_id).limit(1)
        )
        has_alert_rules = session.scalar(
            select(AlertRule.id).where(AlertRule.device_id == device_id).limit(1)
        )
        has_events = session.scalar(
            select(Event.id).where(Event.device_id == device_id).limit(1)
        )
        if has_readings is not None or has_alert_rules is not None or has_events is not None:
            raise HTTPException(status_code=409, detail="Device has dependent records")
        old_values = {"name": device.name, "location_id": device.location_id}
        try:
            session.delete(device)
            session.flush()
        except IntegrityError:
            session.rollback()
            raise HTTPException(
                status_code=409, detail="Device has dependent records"
            ) from None
        add_change_history(
            session,
            "device",
            device_id,
            "delete",
            changed_by,
            {"old": old_values},
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @application.post(
        "/api/devices",
        status_code=201,
        response_model=DeviceCreated,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Location not found"},
        },
    )
    def create_device(
        payload: DeviceCreate,
        session: DatabaseSession,
        changed_by: Annotated[
            str | None, Header(alias="X-Changed-By", max_length=100)
        ] = None,
    ) -> DeviceCreated:
        if session.get(Location, payload.location_id) is None:
            raise HTTPException(status_code=404, detail="Location not found")
        key = secrets.token_urlsafe(32)
        key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()
        device = Device(
            name=payload.name,
            location_id=payload.location_id,
            key_hash=key_hash,
        )
        session.add(device)
        session.flush()
        add_change_history(
            session,
            "device",
            device.id,
            "create",
            changed_by,
            {"new": {"name": device.name, "location_id": device.location_id}},
        )
        return DeviceCreated(
            id=device.id,
            name=payload.name,
            location_id=payload.location_id,
            key=key,
        )

    @application.get(
        "/api/devices/{device_id}/history",
        response_model=list[ChangeHistoryResponse],
    )
    def list_device_change_history(
        device_id: Annotated[int, Path(gt=0)], session: DatabaseSession
    ) -> list[ChangeHistoryResponse]:
        return list_change_history(session, "device", device_id)

    @application.get(
        "/api/devices/{device_id}/readings",
        response_model=list[ReadingResponse],
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Device not found"},
        },
    )
    def list_device_readings(
        device_id: Annotated[int, Path(gt=0)],
        session: DatabaseSession,
        from_time: datetime | None = Query(
            default=None,
            alias="from",
            description="Inclusive ISO 8601 timestamp with a UTC offset.",
        ),
        to_time: datetime | None = Query(
            default=None,
            alias="to",
            description="Inclusive ISO 8601 timestamp with a UTC offset.",
        ),
        limit: int = Query(default=100, ge=1, le=1000),
    ) -> list[ReadingResponse]:
        if session.get(Device, device_id) is None:
            raise HTTPException(status_code=404, detail="Device not found")
        if any(
            value is not None and (value.tzinfo is None or value.utcoffset() is None)
            for value in (from_time, to_time)
        ):
            raise HTTPException(status_code=400, detail="Invalid request data")

        start = as_utc(from_time)
        end = as_utc(to_time)
        if start is not None and end is not None and start > end:
            raise HTTPException(status_code=400, detail="Invalid request data")

        statement = select(Reading).where(Reading.device_id == device_id)
        if start is not None:
            statement = statement.where(Reading.measured_at >= start)
        if end is not None:
            statement = statement.where(Reading.measured_at <= end)
        readings = session.scalars(
            statement.order_by(Reading.measured_at.desc(), Reading.id.desc()).limit(
                limit
            )
        ).all()
        return [reading_response(reading) for reading in readings]

    @application.get(
        "/api/devices/{device_id}/readings/hourly",
        response_model=list[HourlyReadingResponse],
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Device not found"},
        },
    )
    def list_hourly_device_readings(
        device_id: Annotated[int, Path(gt=0)],
        session: DatabaseSession,
        hours: int = Query(default=24, ge=1, le=168),
    ) -> list[HourlyReadingResponse]:
        if session.get(Device, device_id) is None:
            raise HTTPException(status_code=404, detail="Device not found")

        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        dialect = session.get_bind().dialect.name
        if dialect == "postgresql":
            hour_bucket = func.date_trunc(
                "hour", func.timezone("UTC", Reading.measured_at)
            )
        elif dialect == "sqlite":
            hour_bucket = func.strftime("%Y-%m-%d %H:00:00", Reading.measured_at)
        else:
            raise RuntimeError(f"Hourly aggregation is unsupported for {dialect}")

        rows = session.execute(
            select(
                hour_bucket.label("hour"),
                func.avg(Reading.db_avg).label("db_avg"),
                func.min(Reading.db_min).label("db_min"),
                func.max(Reading.db_max).label("db_max"),
                func.count(Reading.id).label("count"),
            )
            .where(
                Reading.device_id == device_id,
                Reading.measured_at >= cutoff,
            )
            .group_by(hour_bucket)
            .order_by(hour_bucket)
        ).all()
        result = []
        for row in rows:
            hour = row.hour
            if isinstance(hour, str):
                hour = datetime.fromisoformat(hour)
            utc_hour = as_utc(hour)
            assert utc_hour is not None
            result.append(
                HourlyReadingResponse(
                    hour=utc_hour,
                    db_avg=row.db_avg,
                    db_min=row.db_min,
                    db_max=row.db_max,
                    count=row.count,
                )
            )
        return result

    @application.post(
        "/api/readings",
        status_code=201,
        response_model=ReadingResponse,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            401: {"model": ErrorResponse, "description": "Invalid device key"},
        },
    )
    def create_reading(
        payload: ReadingCreate,
        request: Request,
        session: DatabaseSession,
        device_key: str = Header(..., alias="X-Device-Key"),
    ) -> ReadingResponse:
        if not device_key:
            raise HTTPException(
                status_code=401, detail="Invalid or missing device key"
            )
        candidate_hash = hashlib.sha256(device_key.encode("utf-8")).hexdigest()
        device = session.scalar(
            locked_device_query(Device.key_hash == candidate_hash).limit(1)
        )
        if device is None:
            raise HTTPException(
                status_code=401, detail="Invalid or missing device key"
            )

        received_at = datetime.now(timezone.utc)
        measured_at = payload.measured_at or received_at
        if measured_at > received_at + timedelta(minutes=5):
            raise HTTPException(status_code=400, detail="Invalid request data")

        reading = Reading(
            device_id=device.id,
            measured_at=measured_at,
            received_at=received_at,
            db_avg=payload.db_avg,
            db_min=payload.db_min,
            db_max=payload.db_max,
        )
        add_online_transition(session, device.id, received_at)
        device.last_seen_at = received_at
        session.add(reading)
        session.flush()
        add_threshold_events(
            session,
            device.id,
            reading,
            request.app.state.device_offline_after_seconds,
        )
        session.flush()
        return reading_response(reading)

    @application.get(
        "/api/alert-rules",
        response_model=list[AlertRuleResponse],
    )
    def list_alert_rules(session: DatabaseSession) -> list[AlertRuleResponse]:
        rules = session.scalars(select(AlertRule).order_by(AlertRule.id)).all()
        return [alert_rule_response(rule) for rule in rules]

    @application.post(
        "/api/alert-rules",
        status_code=201,
        response_model=AlertRuleResponse,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Device not found"},
        },
    )
    def create_alert_rule(
        payload: AlertRuleCreate,
        session: DatabaseSession,
        changed_by: Annotated[
            str | None, Header(alias="X-Changed-By", max_length=100)
        ] = None,
    ) -> AlertRuleResponse:
        if payload.device_id is not None and session.get(Device, payload.device_id) is None:
            raise HTTPException(status_code=404, detail="Device not found")
        rule = AlertRule(**payload.model_dump())
        session.add(rule)
        session.flush()
        add_change_history(
            session,
            "alert_rule",
            rule.id,
            "create",
            changed_by,
            {"new": payload.model_dump()},
        )
        return alert_rule_response(rule)

    @application.get(
        "/api/alert-rules/{rule_id}/history",
        response_model=list[ChangeHistoryResponse],
    )
    def list_alert_rule_change_history(
        rule_id: Annotated[int, Path(gt=0)], session: DatabaseSession
    ) -> list[ChangeHistoryResponse]:
        return list_change_history(session, "alert_rule", rule_id)

    @application.put(
        "/api/alert-rules/{rule_id}",
        response_model=AlertRuleResponse,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Rule or device not found"},
        },
    )
    def update_alert_rule(
        rule_id: Annotated[int, Path(gt=0)],
        payload: AlertRuleUpdate,
        session: DatabaseSession,
        changed_by: Annotated[
            str | None, Header(alias="X-Changed-By", max_length=100)
        ] = None,
    ) -> AlertRuleResponse:
        rule = session.scalar(locked_alert_rule_query(AlertRule.id == rule_id))
        if rule is None:
            raise HTTPException(status_code=404, detail="Alert rule not found")
        if payload.device_id is not None and session.get(Device, payload.device_id) is None:
            raise HTTPException(status_code=404, detail="Device not found")
        old_values = alert_rule_history_values(rule)
        for field, value in payload.model_dump().items():
            setattr(rule, field, value)
        session.flush()
        add_change_history(
            session,
            "alert_rule",
            rule.id,
            "update",
            changed_by,
            {"old": old_values, "new": alert_rule_history_values(rule)},
        )
        return alert_rule_response(rule)

    @application.delete(
        "/api/alert-rules/{rule_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Alert rule not found"},
            409: {"model": ErrorResponse, "description": "Rule has events"},
        },
    )
    def delete_alert_rule(
        rule_id: Annotated[int, Path(gt=0)],
        session: DatabaseSession,
        changed_by: Annotated[
            str | None, Header(alias="X-Changed-By", max_length=100)
        ] = None,
    ) -> Response:
        rule = session.scalar(locked_alert_rule_query(AlertRule.id == rule_id))
        if rule is None:
            raise HTTPException(status_code=404, detail="Alert rule not found")
        has_events = session.scalar(
            select(Event.id).where(Event.alert_rule_id == rule_id).limit(1)
        )
        if has_events is not None:
            raise HTTPException(status_code=409, detail="Alert rule has events")
        old_values = alert_rule_history_values(rule)
        try:
            session.delete(rule)
            session.flush()
        except IntegrityError:
            session.rollback()
            raise HTTPException(status_code=409, detail="Alert rule has events") from None
        add_change_history(
            session,
            "alert_rule",
            rule_id,
            "delete",
            changed_by,
            {"old": old_values},
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @application.get(
        "/api/events",
        response_model=list[EventResponse],
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Device not found"},
        },
    )
    def list_events(
        session: DatabaseSession,
        device_id: int | None = Query(default=None, gt=0),
        event_type: str | None = Query(
            default=None,
            alias="type",
            pattern="^(noise_threshold|device_offline|device_online)$",
        ),
        from_time: datetime | None = Query(
            default=None, alias="from", description="Inclusive ISO 8601 time with offset."
        ),
        to_time: datetime | None = Query(
            default=None, alias="to", description="Inclusive ISO 8601 time with offset."
        ),
        limit: int = Query(default=100, ge=1, le=1000),
        offset: int = Query(default=0, ge=0),
    ) -> list[EventResponse]:
        if device_id is not None and session.get(Device, device_id) is None:
            raise HTTPException(status_code=404, detail="Device not found")
        if any(
            value is not None and (value.tzinfo is None or value.utcoffset() is None)
            for value in (from_time, to_time)
        ):
            raise HTTPException(status_code=400, detail="Invalid request data")
        start = as_utc(from_time)
        end = as_utc(to_time)
        if start is not None and end is not None and start > end:
            raise HTTPException(status_code=400, detail="Invalid request data")

        statement = select(Event)
        if device_id is not None:
            statement = statement.where(Event.device_id == device_id)
        if event_type is not None:
            statement = statement.where(Event.type == event_type)
        if start is not None:
            statement = statement.where(Event.started_at >= start)
        if end is not None:
            statement = statement.where(Event.started_at <= end)
        events = session.scalars(
            statement.order_by(Event.started_at.desc(), Event.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
        return [event_response(event) for event in events]

    @application.patch(
        "/api/events/{event_id}",
        response_model=EventResponse,
        responses={
            400: {"model": ErrorResponse, "description": "Invalid request data"},
            404: {"model": ErrorResponse, "description": "Event not found"},
        },
    )
    def update_event_acknowledgement(
        event_id: Annotated[int, Path(gt=0)],
        payload: EventAcknowledgementUpdate,
        session: DatabaseSession,
    ) -> EventResponse:
        event = session.get(Event, event_id)
        if event is None:
            raise HTTPException(status_code=404, detail="Event not found")
        event.acknowledged = payload.acknowledged
        session.flush()
        return event_response(event)

    def custom_openapi() -> dict[str, Any]:
        if application.openapi_schema:
            return application.openapi_schema
        schema = get_openapi(
            title=application.title,
            version=application.version,
            routes=application.routes,
        )
        for path_item in schema["paths"].values():
            for operation in path_item.values():
                if isinstance(operation, dict) and "responses" in operation:
                    operation["responses"].pop("422", None)
        application.openapi_schema = schema
        return schema

    application.openapi = custom_openapi
    return application


app = create_app()
