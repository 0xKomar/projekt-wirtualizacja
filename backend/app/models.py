from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Location(Base):
    __tablename__ = "locations"
    __table_args__ = (
        CheckConstraint("lat >= -90 AND lat <= 90", name="ck_locations_lat_range"),
        CheckConstraint("lon >= -180 AND lon <= 180", name="ck_locations_lon_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)

    devices: Mapped[list["Device"]] = relationship(back_populates="location")


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    location_id: Mapped[int] = mapped_column(
        ForeignKey(
            "locations.id",
            ondelete="RESTRICT",
            name="fk_devices_location_id_locations",
        ),
        nullable=False,
        index=True,
    )
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    location: Mapped[Location] = relationship(back_populates="devices")
    readings: Mapped[list["Reading"]] = relationship(back_populates="device")


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (
        CheckConstraint(
            "db_min >= 0 AND db_min <= db_avg AND db_avg <= db_max AND db_max <= 150",
            name="ck_readings_level_range_and_order",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[int] = mapped_column(
        ForeignKey(
            "devices.id",
            ondelete="RESTRICT",
            name="fk_readings_device_id_devices",
        ),
        nullable=False,
        index=True,
    )
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    db_avg: Mapped[float] = mapped_column(Float, nullable=False)
    db_min: Mapped[float] = mapped_column(Float, nullable=False)
    db_max: Mapped[float] = mapped_column(Float, nullable=False)

    device: Mapped[Device] = relationship(back_populates="readings")


class AlertRule(Base):
    __tablename__ = "alert_rules"
    __table_args__ = (
        CheckConstraint(
            "threshold_db >= 0 AND threshold_db <= 150",
            name="ck_alert_rules_threshold_range",
        ),
        CheckConstraint(
            "min_duration_seconds > 0",
            name="ck_alert_rules_min_duration_positive",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "devices.id",
            ondelete="RESTRICT",
            name="fk_alert_rules_device_id_devices",
        ),
        nullable=True,
        index=True,
    )
    threshold_db: Mapped[float] = mapped_column(Float, nullable=False)
    min_duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(
            "type IN ('noise_threshold', 'device_offline', 'device_online')",
            name="ck_events_type",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[int] = mapped_column(
        ForeignKey(
            "devices.id",
            ondelete="RESTRICT",
            name="fk_events_device_id_devices",
        ),
        nullable=False,
        index=True,
    )
    alert_rule_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "alert_rules.id",
            ondelete="RESTRICT",
            name="fk_events_alert_rule_id_alert_rules",
        ),
        nullable=True,
        index=True,
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ChangeHistory(Base):
    __tablename__ = "change_history"
    __table_args__ = (
        CheckConstraint(
            "resource IN ('location', 'device', 'alert_rule')",
            name="ck_change_history_resource",
        ),
        CheckConstraint(
            "action IN ('create', 'update', 'delete')",
            name="ck_change_history_action",
        ),
        Index(
            "ix_change_history_resource_record_changed_at",
            "resource",
            "record_id",
            "changed_at",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resource: Mapped[str] = mapped_column(String(32), nullable=False)
    record_id: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(100), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    changes: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
