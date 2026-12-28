CREATE TABLE IF NOT EXISTS live_predictions (
    location_id bigint NOT NULL REFERENCES openaq_stations(location_id),
    sensor_id bigint NOT NULL,
    target_start timestamptz NOT NULL,
    issued_at timestamptz NOT NULL,
    published_at timestamptz NOT NULL,
    delay smallint NOT NULL CHECK (delay IN (1, 2)),
    revision text NOT NULL,
    last_pm double precision NOT NULL CHECK (last_pm >= 0),
    probability double precision CHECK (probability BETWEEN 0 AND 1),
    lower_pm double precision NOT NULL CHECK (lower_pm >= 0),
    upper_pm double precision NOT NULL CHECK (upper_pm >= lower_pm),
    warning boolean NOT NULL,
    actual double precision CHECK (actual >= 0),
    checked_at timestamptz,
    PRIMARY KEY (target_start, location_id, delay),
    CHECK (issued_at <= published_at AND published_at < target_start + interval '1 hour')
);
