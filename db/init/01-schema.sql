-- The Postgres image runs this once when PGDATA is first initialized.
BEGIN;

CREATE TABLE IF NOT EXISTS locations (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    lat FLOAT NOT NULL,
    lon FLOAT NOT NULL,
    CONSTRAINT ck_locations_lat_range CHECK (lat >= -90 AND lat <= 90),
    CONSTRAINT ck_locations_lon_range CHECK (lon >= -180 AND lon <= 180)
);

CREATE TABLE IF NOT EXISTS devices (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    location_id INTEGER NOT NULL,
    key_hash VARCHAR(64) NOT NULL UNIQUE,
    last_seen_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT fk_devices_location_id_locations
        FOREIGN KEY (location_id) REFERENCES locations (id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS readings (
    id SERIAL PRIMARY KEY,
    device_id INTEGER NOT NULL,
    measured_at TIMESTAMP WITH TIME ZONE NOT NULL,
    received_at TIMESTAMP WITH TIME ZONE NOT NULL,
    db_avg FLOAT NOT NULL,
    db_min FLOAT NOT NULL,
    db_max FLOAT NOT NULL,
    CONSTRAINT ck_readings_level_range_and_order
        CHECK (db_min >= 0 AND db_min <= db_avg AND db_avg <= db_max AND db_max <= 150),
    CONSTRAINT fk_readings_device_id_devices
        FOREIGN KEY (device_id) REFERENCES devices (id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS alert_rules (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    device_id INTEGER,
    threshold_db FLOAT NOT NULL,
    min_duration_seconds INTEGER NOT NULL,
    enabled BOOLEAN NOT NULL,
    CONSTRAINT ck_alert_rules_threshold_range
        CHECK (threshold_db >= 0 AND threshold_db <= 150),
    CONSTRAINT ck_alert_rules_min_duration_positive
        CHECK (min_duration_seconds > 0),
    CONSTRAINT fk_alert_rules_device_id_devices
        FOREIGN KEY (device_id) REFERENCES devices (id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS events (
    id SERIAL PRIMARY KEY,
    device_id INTEGER NOT NULL,
    alert_rule_id INTEGER,
    type VARCHAR(32) NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL,
    description VARCHAR(255) NOT NULL,
    dedupe_key VARCHAR(200) NOT NULL UNIQUE,
    acknowledged BOOLEAN NOT NULL,
    CONSTRAINT ck_events_type
        CHECK (type IN ('noise_threshold', 'device_offline', 'device_online')),
    CONSTRAINT fk_events_device_id_devices
        FOREIGN KEY (device_id) REFERENCES devices (id) ON DELETE RESTRICT,
    CONSTRAINT fk_events_alert_rule_id_alert_rules
        FOREIGN KEY (alert_rule_id) REFERENCES alert_rules (id) ON DELETE RESTRICT
);

-- Historical rows intentionally have no resource foreign key so they survive deletion.
CREATE TABLE IF NOT EXISTS change_history (
    id SERIAL PRIMARY KEY,
    resource VARCHAR(32) NOT NULL,
    record_id INTEGER NOT NULL,
    action VARCHAR(16) NOT NULL,
    changed_by VARCHAR(100) NOT NULL,
    changed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    changes JSON NOT NULL,
    CONSTRAINT ck_change_history_resource
        CHECK (resource IN ('location', 'device', 'alert_rule')),
    CONSTRAINT ck_change_history_action
        CHECK (action IN ('create', 'update', 'delete'))
);

CREATE INDEX IF NOT EXISTS ix_devices_location_id ON devices (location_id);
CREATE INDEX IF NOT EXISTS ix_readings_device_id ON readings (device_id);
CREATE INDEX IF NOT EXISTS ix_alert_rules_device_id ON alert_rules (device_id);
CREATE INDEX IF NOT EXISTS ix_events_device_id ON events (device_id);
CREATE INDEX IF NOT EXISTS ix_events_alert_rule_id ON events (alert_rule_id);
CREATE INDEX IF NOT EXISTS ix_events_type ON events (type);
CREATE INDEX IF NOT EXISTS ix_change_history_resource_record_changed_at
    ON change_history (resource, record_id, changed_at, id);

COMMIT;
