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
