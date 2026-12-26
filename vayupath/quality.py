from collections import Counter
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import NamedTuple
from zoneinfo import ZoneInfo

from .sources import NCR_BBOX, VARIABLES, station_city

IST = ZoneInfo("Asia/Kolkata")
MAX_AGE = timedelta(hours=3)
WEST, SOUTH, EAST, NORTH = map(float, NCR_BBOX.split(","))


class OpenAQReading(NamedTuple):
    location_id: int
    station: str
    latitude: float
    longitude: float
    sensor_id: int
    measured_at: datetime
    pm25: float


def number(value):
    if isinstance(value, bool):
        raise ValueError
    result = float(value)
    if not isfinite(result):
        raise ValueError
    return result


def clean_air(rows, city, fetched_at, *, fresh_only=False):
    seen = set()
    accepted = []
    ages = []
    rejected = Counter()
    for row in rows:
        if not isinstance(row, dict):
            rejected["invalid_record"] += 1
            continue
        if row.get("city") != city or row.get("pollutant_id") != "PM2.5":
            rejected["wrong_city_or_pollutant"] += 1
            continue
        station = row.get("station")
        station = station.strip() if isinstance(station, str) else ""
        if not station:
            rejected["missing_station"] += 1
            continue

        try:
            local_time = datetime.strptime(row["last_update"], "%d-%m-%Y %H:%M:%S")
            updated_at = local_time.replace(tzinfo=IST).astimezone(UTC)
        except (KeyError, ValueError, TypeError):
            rejected["invalid_time"] += 1
            continue
        if updated_at > fetched_at:
            rejected["future_update"] += 1
            continue
        try:
            reported_average = row.get("pollutant_avg", row.get("avg_value"))
            value = number(reported_average)
            if value < 0:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            rejected["invalid_average"] += 1
            continue
        reading_key = (station, updated_at)
        if reading_key in seen:
            rejected["duplicate"] += 1
            continue
        seen.add(reading_key)

        age = fetched_at - updated_at
        ages.append(int(age.total_seconds() / 60))
        if fresh_only and age > MAX_AGE:
            rejected["stale"] += 1
            continue
        accepted.append((station, updated_at, value))

    report = {
        "received": len(rows),
        "accepted": len(accepted),
        "rejected": dict(rejected),
        "stations": len({station for station, _, _ in accepted}),
        "oldest_update_minutes": max(ages, default=None),
        "stale_over_3h": sum(age > 180 for age in ages),
    }
    return accepted, report


def clean_weather(payload, fetched_at):
    if payload["utc_offset_seconds"] != 0:
        raise ValueError("Expected UTC weather")
    hourly = payload["hourly"]
    forecast_times = hourly["time"]
    for field, unit in VARIABLES.items():
        if payload["hourly_units"][field] != unit or len(hourly[field]) != len(forecast_times):
            raise ValueError(f"Check unit or length for {field}")

    forecasts = []
    for hour_index, time in enumerate(forecast_times):
        valid_at = datetime.strptime(time, "%Y-%m-%dT%H:%M").replace(tzinfo=UTC)
        if valid_at <= fetched_at:
            continue
        if forecasts and valid_at != forecasts[-1][0] + timedelta(hours=1):
            raise ValueError("Gap or duplicate in weather forecast")
        values = {field: number(hourly[field][hour_index]) for field in VARIABLES}
        forecasts.append((valid_at, values))
    next_hour = fetched_at.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    if len(forecasts) < 24 or forecasts[0][0] != next_hour:
        raise ValueError("Expected the next 24 UTC hours")
    return forecasts[:24]


def _read_pm25(station, reading):
    latitude = number(station["coordinates"]["latitude"])
    longitude = number(station["coordinates"]["longitude"])
    pm25 = number(reading["value"])
    measured_at = datetime.fromisoformat(reading["datetime"]["utc"])

    if not (SOUTH <= latitude <= NORTH and WEST <= longitude <= EAST):
        raise ValueError
    if pm25 < 0 or not measured_at.tzinfo:
        raise ValueError
    return OpenAQReading(
        station["id"], station["name"], latitude, longitude,
        reading["sensorsId"], measured_at.astimezone(UTC), pm25,
    )


def _station_readings(item, city, rejected):
    if not item.get("readings"):
        reason = "request_failed" if "error" in item else "no_pm25"
        rejected[reason] += 1
        return

    parameters = None
    for reading in item["readings"]:
        try:
            station = item["station"]
            location_id = station["id"]
            sensor_id = reading["sensorsId"]
            if (
                reading["locationsId"] != location_id
                or station_city(station["name"]) != city
                or type(location_id) is not int
                or type(sensor_id) is not int
            ):
                rejected["wrong_station"] += 1
                continue

            if parameters is None:
                parameters = {sensor["id"]: sensor["parameter"] for sensor in station["sensors"]}
            parameter = parameters[sensor_id]
            if parameter["name"] != "pm25" or parameter["units"] != "µg/m³":
                rejected["wrong_parameter_or_unit"] += 1
                continue

            yield _read_pm25(station, reading)
        except (ValueError, TypeError, KeyError, OverflowError):
            rejected["invalid_record"] += 1


def clean_openaq(snapshot, city, fetched_at):
    latest_by_location = {}
    newest = None
    rejected = Counter()
    for item in snapshot:
        for measurement in _station_readings(item, city, rejected):
            if measurement.measured_at > fetched_at:
                rejected["future"] += 1
                continue
            if newest is None or measurement.measured_at > newest:
                newest = measurement.measured_at
            if fetched_at - measurement.measured_at > MAX_AGE:
                rejected["stale"] += 1
                continue

            location_id = measurement.location_id
            previous = latest_by_location.get(location_id)
            if previous is not None:
                rejected["duplicate_location"] += 1
                if previous.measured_at >= measurement.measured_at:
                    continue
            latest_by_location[location_id] = measurement

    rows = list(latest_by_location.values())
    ages = [int((fetched_at - row.measured_at).total_seconds() / 60) for row in rows]
    report = {
        "discovered": len(snapshot),
        "newest_measurement_utc": newest.isoformat() if newest else None,
        "accepted": len(rows),
        "rejected": dict(rejected),
        "oldest_update_minutes": max(ages, default=None),
    }
    return rows, report
