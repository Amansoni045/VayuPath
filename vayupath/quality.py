"""Pure transformations. No network, database or wall clock required."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from math import isfinite
from zoneinfo import ZoneInfo

from .sources import VARIABLES

IST = ZoneInfo("Asia/Kolkata")


def number(value):
    if isinstance(value, bool):
        raise ValueError
    result = float(value)
    if not isfinite(result):
        raise ValueError
    return result


def clean_air(rows, city, fetched_at):
    accepted = {}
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
            local = datetime.strptime(row["last_update"], "%d-%m-%Y %H:%M:%S")
            updated = local.replace(tzinfo=IST).astimezone(UTC)
        except (KeyError, ValueError, TypeError):
            rejected["invalid_time"] += 1
            continue
        if updated > fetched_at:
            rejected["future_update"] += 1
            continue
        try:
            value = number(row.get("pollutant_avg", row.get("avg_value")))
            if value < 0:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            rejected["invalid_average"] += 1
            continue
        identity = (station.strip(), updated)
        if identity in accepted:
            rejected["duplicate"] += 1
            continue
        accepted[identity] = value
    ages = [int((fetched_at - ts).total_seconds() / 60) for _, ts in accepted]
    report = {
        "received": len(rows), "accepted": len(accepted), "rejected": dict(rejected),
        "stations": len({name for name, _ in accepted}),
        "oldest_update_minutes": max(ages, default=None),
        "stale_over_3h": sum(age > 180 for age in ages),
    }
    return [(name, ts, value) for (name, ts), value in accepted.items()], report


def clean_weather(payload, fetched_at):
    if payload["utc_offset_seconds"] != 0:
        raise ValueError("Expected UTC weather")
    hourly = payload["hourly"]
    times = hourly["time"]
    for field, unit in VARIABLES.items():
        if payload["hourly_units"][field] != unit or len(hourly[field]) != len(times):
            raise ValueError(f"Check unit or length for {field}")

    forecasts = []
    for i, time in enumerate(times):
        valid_at = datetime.strptime(time, "%Y-%m-%dT%H:%M").replace(tzinfo=UTC)
        if valid_at <= fetched_at:
            continue
        if forecasts and valid_at != forecasts[-1][0] + timedelta(hours=1):
            raise ValueError("Gap or duplicate in weather forecast")
        values = {field: number(hourly[field][i]) for field in VARIABLES}
        forecasts.append((valid_at, values))
    next_hour = fetched_at.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    if len(forecasts) < 24 or forecasts[0][0] != next_hour:
        raise ValueError("Expected the next 24 UTC hours")
    return forecasts[:24]
