WITH batch AS (
    SELECT * FROM snapshots WHERE slot = (SELECT max(slot) FROM snapshots)
), air AS (
    SELECT batch.city, count(DISTINCT reading.location_id) AS stations,
           count(*) AS readings,
           count(*) FILTER (WHERE reading.measured_at > batch.fetched_at
               OR reading.measured_at < batch.fetched_at - interval '3 hours'
               OR reading.pm25_ug_m3 < 0 OR station.city <> batch.city) AS errors
    FROM batch
    JOIN openaq_pm25 reading ON reading.snapshot_id = batch.id
    JOIN openaq_stations station ON station.location_id = reading.location_id
    GROUP BY batch.city
), weather AS (
    SELECT batch.city, count(DISTINCT forecast.valid_at) AS hours,
           bool_and(forecast.valid_at > batch.fetched_at
                    AND forecast.valid_at <= batch.fetched_at + interval '24 hours'
                    AND date_trunc('hour', forecast.valid_at AT TIME ZONE 'UTC')
                        = forecast.valid_at AT TIME ZONE 'UTC'
                    AND forecast.variables ?& ARRAY['temperature_2m','relative_humidity_2m',
                        'wind_speed_10m','wind_direction_10m','precipitation']) AS valid
    FROM batch
    JOIN weather_forecasts forecast ON forecast.snapshot_id = batch.id
    GROUP BY batch.city
), fallback AS (
    SELECT batch.city, count(*) AS averages
    FROM batch
    JOIN cpcb_averages average_row ON average_row.snapshot_id = batch.id
    GROUP BY batch.city
)
SELECT batch.city, count(*) AS snapshots,
       coalesce(air.stations, 0) AS stations,
       coalesce(air.readings, 0) AS pm25_rows,
       coalesce(air.errors, 0) AS pm25_errors,
       coalesce(fallback.averages, 0) AS cpcb_rows,
       coalesce(weather.hours, 0) AS weather_hours,
       coalesce(weather.valid AND weather.hours = 24, false) AS weather_ok
FROM batch
LEFT JOIN air USING (city)
LEFT JOIN weather USING (city)
LEFT JOIN fallback USING (city)
GROUP BY batch.city, air.stations, air.readings, air.errors, fallback.averages, weather.hours, weather.valid
ORDER BY batch.city;
