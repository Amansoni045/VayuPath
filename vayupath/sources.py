from time import monotonic, sleep

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

OPENAQ = "https://api.openaq.org/v3"
NCR_BBOX = "76.8,28.2,77.7,28.95"  # west, south, east, north
CPCB = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
WEATHER = "https://api.open-meteo.com/v1/forecast"

# Approximate city reference points, not monitoring station coordinates.
CITIES = {
    "Delhi": (28.61, 77.21),
    "Noida": (28.54, 77.39),
    "Greater Noida": (28.47, 77.50),
    "Ghaziabad": (28.67, 77.45),
    "Gurugram": (28.46, 77.03),
    "Faridabad": (28.41, 77.32),
}
CPCB_STATES = {
    "Delhi": "Delhi",
    "Noida": "Uttar Pradesh",
    "Greater Noida": "Uttar Pradesh",
    "Ghaziabad": "Uttar Pradesh",
    "Gurugram": "Haryana",
    "Faridabad": "Haryana",
}
VARIABLES = {
    "temperature_2m": "°C",
    "relative_humidity_2m": "%",
    "wind_speed_10m": "m/s",
    "wind_direction_10m": "°",
    "precipitation": "mm",
}


def client():
    session = requests.Session()
    session.headers["User-Agent"] = "VayuPath/0.1 (+https://github.com/Amansoni045/VayuPath)"
    retry_policy = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
    session.mount("https://", HTTPAdapter(max_retries=retry_policy))
    return session


def fetch(session, url, params):
    try:
        response = session.get(url, params=params, timeout=(5, 30))
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        # The original error can contain the CPCB key.
        raise RuntimeError(f"Source request failed at {url} ({type(exc).__name__})") from None


def air_snapshot(session, key, city, *, by_state=False):
    region = {"filters[state]": CPCB_STATES[city]} if by_state else {"filters[city]": city}
    rows = []
    for _ in range(20):
        page = fetch(session, CPCB, {
            "api-key": key,
            "format": "json",
            **region,
            "filters[pollutant_id]": "PM2.5",
            "limit": 100,
            "offset": len(rows),
        })
        page_rows = page["records"]
        if not isinstance(page_rows, list):
            raise ValueError("Unexpected CPCB records format")
        rows.extend(page_rows)
        if len(rows) >= int(page["total"]):
            if by_state:
                return [row for row in rows if isinstance(row, dict) and row.get("city") == city]
            return rows
        if not page_rows:
            break
    raise ValueError(f"Incomplete CPCB pagination for {city}")


def weather_snapshot(session, city):
    latitude, longitude = CITIES[city]
    return fetch(session, WEATHER, {
        "latitude": latitude,
        "longitude": longitude,
        "timezone": "GMT",
        "hourly": ",".join(VARIABLES),
        "wind_speed_unit": "ms",
        "forecast_hours": 26,
    })


def openaq_pages(session, key, path, **params):
    if not key:
        raise ValueError("Missing OPENAQ_API_KEY")
    for page in range(1, 21):
        response = session.get(
            f"{OPENAQ}/{path}",
            headers={"X-API-Key": key},
            params={**params, "limit": 1000, "page": page},
            timeout=(5, 15),
            allow_redirects=False,
        )
        response.raise_for_status()
        data = response.json()
        results = data["results"]
        if not isinstance(results, list):
            raise ValueError("Invalid OpenAQ results")
        yield from results
        if not results or page * data["meta"]["limit"] >= data["meta"]["found"]:
            return
    raise ValueError("Incomplete OpenAQ pagination")


def station_city(name):
    # OpenAQ often leaves locality blank.
    station_address = name.rsplit(" - ", 1)[0]
    labels = [part.strip() for part in station_address.split(",")]
    for label in reversed(labels):
        if label == "New Delhi":
            return "Delhi"
        if label in CITIES:
            return label


def discover_stations(session, key):
    stations = {city: {} for city in CITIES}
    locations = openaq_pages(session, key, "locations", bbox=NCR_BBOX, parameters_id=2)
    for location in locations:
        if location["country"]["code"] != "IN" or location["provider"]["name"] != "CPCB":
            continue
        if location["isMobile"] or not location["isMonitor"]:
            continue
        city = station_city(location["name"])
        if not city:
            continue
        sensors = [sensor for sensor in location["sensors"] if sensor["parameter"]["name"] == "pm25"]
        if not sensors:
            continue

        stations[city][location["id"]] = {
            "id": location["id"],
            "name": location["name"],
            "coordinates": location["coordinates"],
            "sensors": sensors,
            "last": (location.get("datetimeLast") or {}).get("utc"),
        }
    return stations


def openaq_snapshot(session, key, stations):
    snapshot = []
    for station in stations.values():
        start = monotonic()
        item = {"station": station, "readings": []}
        pm25_sensor_ids = {sensor["id"] for sensor in station["sensors"]}
        try:
            latest = openaq_pages(session, key, f"locations/{station['id']}/latest")
            item["readings"] = [reading for reading in latest if reading["sensorsId"] in pm25_sensor_ids]
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            item["error"] = type(exc).__name__
        snapshot.append(item)
        elapsed = monotonic() - start
        sleep(max(0, 1.1 - elapsed))
    return snapshot
