-- Apply once before enabling collection. One successful snapshot per source/city/UTC hour.
CREATE TABLE IF NOT EXISTS snapshots (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source text NOT NULL CHECK (source IN ('cpcb', 'open_meteo')),
    city text NOT NULL,
    slot timestamptz NOT NULL,
    fetched_at timestamptz NOT NULL,
    raw jsonb NOT NULL,
    quality jsonb NOT NULL,
    UNIQUE (source, city, slot)
);

-- PM2.5 only. Source averages remain unverified for use as concentration labels.
CREATE TABLE IF NOT EXISTS cpcb_averages (
    snapshot_id bigint NOT NULL REFERENCES snapshots(id),
    station text NOT NULL,
    updated_at timestamptz NOT NULL,
    reported_avg double precision NOT NULL CHECK (reported_avg >= 0),
    PRIMARY KEY (snapshot_id, station, updated_at)
);

-- Keep the earliest accepted copy. Later revisions remain in the raw snapshots.
CREATE OR REPLACE VIEW first_seen_air AS
SELECT DISTINCT ON (city, station, updated_at)
    city, station, updated_at, reported_avg, fetched_at AS available_at
FROM cpcb_averages JOIN snapshots ON snapshots.id = snapshot_id
ORDER BY city, station, updated_at, fetched_at;

CREATE TABLE IF NOT EXISTS weather_forecasts (
    snapshot_id bigint NOT NULL REFERENCES snapshots(id),
    valid_at timestamptz NOT NULL,
    variables jsonb NOT NULL,
    PRIMARY KEY (snapshot_id, valid_at)
);

-- Upgrade the Week 0 source constraint in place. Apply the file in one transaction.
ALTER TABLE snapshots DROP CONSTRAINT IF EXISTS snapshots_source_check;
ALTER TABLE snapshots ADD CONSTRAINT snapshots_source_check
    CHECK (source IN ('openaq', 'cpcb', 'open_meteo'));

CREATE TABLE IF NOT EXISTS openaq_stations (
    location_id bigint PRIMARY KEY,
    station text NOT NULL,
    city text NOT NULL,
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180)
);

-- Keep CPCB reported averages separate until units and averaging windows are verified.
CREATE TABLE IF NOT EXISTS openaq_pm25 (
    snapshot_id bigint NOT NULL REFERENCES snapshots(id),
    location_id bigint NOT NULL REFERENCES openaq_stations(location_id),
    sensor_id bigint NOT NULL,
    measured_at timestamptz NOT NULL,
    pm25_ug_m3 double precision NOT NULL CHECK (pm25_ug_m3 >= 0 AND pm25_ug_m3 < 'Infinity'),
    PRIMARY KEY (snapshot_id, location_id)
);

CREATE OR REPLACE VIEW first_seen_pm25 AS
SELECT DISTINCT ON (sensor_id, measured_at)
    city, location_id, sensor_id, measured_at, pm25_ug_m3, fetched_at AS available_at
FROM openaq_pm25 JOIN snapshots ON snapshots.id = snapshot_id
ORDER BY sensor_id, measured_at, fetched_at, snapshot_id;
