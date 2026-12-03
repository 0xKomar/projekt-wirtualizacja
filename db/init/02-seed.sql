-- This script runs once on a new Postgres volume. Never inserts device keys.
BEGIN;

INSERT INTO locations (name, lat, lon)
SELECT seeded.name, seeded.lat, seeded.lon
FROM (VALUES
    ('Stary Rynek', 52.4083, 16.9335),
    ('Rondo Kaponiera', 52.4066, 16.9121),
    ('Dworzec', 52.4016, 16.9110),
    ('Malta', 52.4012, 16.9830),
    ('Kampus Piotrowo', 52.4025, 16.9503),
    ('Cytadela', 52.4204, 16.9348)
) AS seeded(name, lat, lon)
WHERE NOT EXISTS (
    SELECT 1
    FROM locations AS existing
    WHERE lower(existing.name) = lower(seeded.name)
);

INSERT INTO alert_rules (name, device_id, threshold_db, min_duration_seconds, enabled)
SELECT 'Demo threshold 70/10', NULL, 70.0, 10, TRUE
WHERE NOT EXISTS (
    SELECT 1
    FROM alert_rules AS existing
    WHERE existing.device_id IS NULL
      AND existing.name = 'Demo threshold 70/10'
      AND existing.threshold_db = 70.0
      AND existing.min_duration_seconds = 10
);

COMMIT;
