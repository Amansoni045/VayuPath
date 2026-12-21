-- Read-only check of the latest collection slot. Count each source before joining
-- so 24 weather rows do not multiply the number of station readings.
WITH batch AS (
    SELECT * FROM snapshots WHERE slot = (SELECT max(slot) FROM snapshots)
), air AS (
    SELECT s.city, count(DISTINCT p.location_id) AS stations,
           count(*) AS readings,
           count(*) FILTER (WHERE p.measured_at > s.fetched_at
               OR p.measured_at < s.fetched_at - interval '3 hours'
               OR p.pm25_ug_m3 < 0 OR a.city <> s.city) AS errors
    FROM batch s JOIN openaq_pm25 p ON p.snapshot_id = s.id
    JOIN openaq_stations a ON a.location_id = p.location_id
    GROUP BY s.city
), weather AS (
    SELECT s.city, count(DISTINCT w.valid_at) AS hours,
           bool_and(w.valid_at > s.fetched_at
                    AND w.valid_at <= s.fetched_at + interval '24 hours'
                    AND date_trunc('hour', w.valid_at AT TIME ZONE 'UTC')
                        = w.valid_at AT TIME ZONE 'UTC'
                    AND w.variables ?& ARRAY['temperature_2m','relative_humidity_2m',
                        'wind_speed_10m','wind_direction_10m','precipitation']) AS valid
    FROM batch s JOIN weather_forecasts w ON w.snapshot_id = s.id
    GROUP BY s.city
), fallback AS (
    SELECT s.city, count(*) AS averages
    FROM batch s JOIN cpcb_averages c ON c.snapshot_id = s.id
    GROUP BY s.city
)
SELECT b.city, count(*) AS snapshots, coalesce(a.stations, 0) AS stations,
       coalesce(a.readings, 0) AS pm25_rows, coalesce(a.errors, 0) AS pm25_errors,
       coalesce(f.averages, 0) AS cpcb_rows, coalesce(w.hours, 0) AS weather_hours,
       coalesce(w.valid AND w.hours = 24, false) AS weather_ok
FROM batch b LEFT JOIN air a USING (city)
LEFT JOIN weather w USING (city) LEFT JOIN fallback f USING (city)
GROUP BY b.city, a.stations, a.readings, a.errors, f.averages, w.hours, w.valid
ORDER BY b.city;
