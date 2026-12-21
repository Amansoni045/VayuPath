"""Network boundary. Only return source data, never request URLs containing keys."""

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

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
VARIABLES = {
    "temperature_2m": "°C",
    "relative_humidity_2m": "%",
    "wind_speed_10m": "m/s",
    "wind_direction_10m": "°",
    "precipitation": "mm",
}


def client():
    session = requests.Session()
    # Identify the collector explicitly. CPCB timed out with the default requests user agent.
    session.headers["User-Agent"] = "VayuPath/0.1 (+https://github.com/Amansoni045/VayuPath)"
    retry = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch(session, url, params):
    try:
        response = session.get(url, params=params, timeout=(5, 30))
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        # requests exceptions can include the api-key query parameter.
        raise RuntimeError(f"Source request failed at {url} ({type(exc).__name__})") from None


def air_snapshot(session, key, city):
    rows = []
    for _ in range(20):
        page = fetch(session, CPCB, {
            "api-key": key, "format": "json", "filters[city]": city,
            "filters[pollutant_id]": "PM2.5", "limit": 100, "offset": len(rows),
        })
        batch = page["records"]
        if not isinstance(batch, list):
            raise ValueError("Unexpected CPCB records format")
        rows.extend(batch)
        if len(rows) >= int(page["total"]):
            return rows
        if not batch:
            break
    raise ValueError(f"Incomplete CPCB pagination for {city}")


def weather_snapshot(session, city):
    lat, lon = CITIES[city]
    return fetch(session, WEATHER, {
        "latitude": lat, "longitude": lon, "timezone": "GMT",
        "hourly": ",".join(VARIABLES), "wind_speed_unit": "ms",
        "forecast_hours": 26,
    })


OPENAQ = "https://api.openaq.org/v3"
NCR_BBOX = "76.8,28.2,77.7,28.95"  # west, south, east, north


def openaq_pages(session, key, path, **params):
    """Send the OpenAQ credential only to OpenAQ, never the shared session."""
    if not key:
        raise ValueError("Missing OPENAQ_API_KEY")
    for page in range(1, 21):
        response = session.get(
            f"{OPENAQ}/{path}", headers={"X-API-Key": key},
            params={**params, "limit": 1000, "page": page},
            timeout=(5, 15), allow_redirects=False,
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
    # OpenAQ locality is often null. Match whole city labels, including New Delhi.
    labels = [part.strip() for part in name.rsplit(" - ", 1)[0].split(",")]
    for label in reversed(labels):
        if label == "New Delhi":
            return "Delhi"
        if label in CITIES:
            return label


def discover_stations(session, key):
    stations = {city: {} for city in CITIES}
    for loc in openaq_pages(session, key, "locations", bbox=NCR_BBOX, parameters_id=2):
        if (loc["country"]["code"] != "IN" or loc["provider"]["name"] != "CPCB"
                or loc["isMobile"] or not loc["isMonitor"]):
            continue
        city = station_city(loc["name"])
        if not city:
            continue
        sensors = [s for s in loc["sensors"] if s["parameter"]["name"] == "pm25"]
        if sensors:
            stations[city][loc["id"]] = {
                "id": loc["id"], "name": loc["name"], "coordinates": loc["coordinates"],
                "sensors": sensors, "last": (loc.get("datetimeLast") or {}).get("utc"),
            }
    return stations


def openaq_snapshot(session, key, stations):
    """One request per location. Keep only the selected PM2.5 sensor payloads."""
    from time import monotonic, sleep

    snapshot = []
    for station in stations.values():
        start = monotonic()
        item = {"station": station, "readings": []}
        ids = {s["id"] for s in station["sensors"]}
        try:
            latest = openaq_pages(session, key, f"locations/{station['id']}/latest")
            item["readings"] = [r for r in latest if r["sensorsId"] in ids]
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            item["error"] = type(exc).__name__
        snapshot.append(item)
        sleep(max(0, 1.1 - (monotonic() - start)))
    return snapshot
