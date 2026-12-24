from collections import Counter
from datetime import UTC, datetime, timedelta
from math import isfinite
from zoneinfo import ZoneInfo

from .sources import NCR_BBOX, VARIABLES, station_city

IST = ZoneInfo("Asia/Kolkata")
MAX_AGE = timedelta(hours=3)
WEST, SOUTH, EAST, NORTH = map(float, NCR_BBOX.split(","))


def number(value):
    if isinstance(value, bool):
        raise ValueError
    result = float(value)
    if not isfinite(result):
        raise ValueError
    return result


def clean_air(rows, city, fetched_at):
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
        if not isinstance(station, str) or not station.strip():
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
        station = station.strip()
        if (station, updated_at) in seen:
            rejected["duplicate"] += 1
            continue
        seen.add((station, updated_at))
        accepted.append((station, updated_at, value))
        ages.append(int((fetched_at - updated_at).total_seconds() / 60))

    report = {
        "received": len(rows),
        "accepted": len(accepted),
        "rejected": dict(rejected),
        "stations": len({name for name, _ in seen}),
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


def _matches_station(station, reading, city):
    if reading["locationsId"] != station["id"]:
        return False
    if station_city(station["name"]) != city:
        return False
    return type(station["id"]) is int and type(reading["sensorsId"]) is int


def _read_pm25(station, reading):
    latitude = number(station["coordinates"]["latitude"])
    longitude = number(station["coordinates"]["longitude"])
    pm25 = number(reading["value"])
    measured_at = datetime.fromisoformat(reading["datetime"]["utc"])

    if not (SOUTH <= latitude <= NORTH and WEST <= longitude <= EAST):
        raise ValueError
    if pm25 < 0 or not measured_at.tzinfo:
        raise ValueError
    return latitude, longitude, measured_at.astimezone(UTC), pm25


def clean_openaq(snapshot, city, fetched_at):
    latest_by_location = {}
    rejected = Counter()

    for item in snapshot:
        if not item.get("readings"):
            reason = "request_failed" if "error" in item else "no_pm25"
            rejected[reason] += 1
            continue

        for reading in item["readings"]:
            try:
                station = item["station"]
                location_id = station["id"]
                sensor_id = reading["sensorsId"]
                if not _matches_station(station, reading, city):
                    rejected["wrong_station"] += 1
                    continue

                parameters = {sensor["id"]: sensor["parameter"] for sensor in station["sensors"]}
                parameter = parameters[sensor_id]
                if parameter["name"] != "pm25" or parameter["units"] != "µg/m³":
                    rejected["wrong_parameter_or_unit"] += 1
                    continue

                latitude, longitude, measured_at, pm25 = _read_pm25(station, reading)
            except (ValueError, TypeError, KeyError, OverflowError):
                rejected["invalid_record"] += 1
                continue

            if measured_at > fetched_at:
                rejected["future"] += 1
                continue
            if fetched_at - measured_at > MAX_AGE:
                rejected["stale"] += 1
                continue

            if location_id in latest_by_location:
                rejected["duplicate_location"] += 1
                *_, previous_time, _ = latest_by_location[location_id]
                if previous_time >= measured_at:
                    continue

            latest_by_location[location_id] = (
                location_id, station["name"], latitude, longitude, sensor_id, measured_at, pm25
            )

    rows = list(latest_by_location.values())
    ages = [int((fetched_at - timestamp).total_seconds() / 60) for *_, timestamp, _ in rows]
    report = {
        "discovered": len(snapshot),
        "accepted": len(rows),
        "rejected": dict(rejected),
        "oldest_update_minutes": max(ages, default=None),
    }
    return rows, report
