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
