"""One-hour station probabilities for the current IST hour."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import Booster
from scipy.special import expit

from ..quality import MAX_AGE
from ..sources import CITIES, client
from .evaluation import HIGH_PM
from .features import HOUR, hourly_panels, weather_features
from .risk_features import calibration_inputs, signals
from .weather import UNITS, URL

ROOT = Path(__file__).parent
HISTORY = """
SELECT DISTINCT ON (p.location_id, measured_at)
       p.location_id, station, s.city, latitude, longitude, measured_at, pm25_ug_m3, p.sensor_id
FROM openaq_pm25 p JOIN snapshots b ON b.id = p.snapshot_id
JOIN openaq_stations s ON s.location_id = p.location_id
WHERE b.fetched_at BETWEEN %s AND %s AND measured_at BETWEEN %s AND %s
  AND measured_at <= b.fetched_at
ORDER BY p.location_id, measured_at, b.fetched_at DESC
"""


def station_inputs(db, issue, now):
    observed = issue - HOUR
    start = observed - 7 * HOUR
    rows = db.execute(HISTORY, (start, now, start, observed)).fetchall()
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows, columns=["location_id", "station", "city", "latitude",
                                        "longitude", "time", "pm25_ug_m3", "sensor_id"])
    frame["end"] = (frame.time - HOUR / 2).dt.ceil("h") + HOUR / 2
    frame = frame[frame.end - frame.time <= HOUR / 2].sort_values("time")
    frame = frame.drop_duplicates(["location_id", "end"], keep="last")
    if frame.empty:
        return pd.DataFrame()
    history, _ = hourly_panels(frame.assign(flags=""))
    meta = frame.drop_duplicates("location_id", keep="last").set_index("location_id")
    context = signals(history, meta)
    for delay in (1, 2):
        end = issue - delay * HOUR
        if end not in history.index or history.loc[end].count() < 10:
            continue
        current = meta[(meta.end == end) & (meta.time + MAX_AGE > now)]
        sites = current.join(context.loc[end]).dropna(subset=["pm", "regional"])
        if not sites.empty:
            break
    else:
        return pd.DataFrame()
    from .regional_history import nearby_changes
    sites["nearby"] = nearby_changes(history, meta).loc[end]
    sites["delay"] = delay
    sites["issue"] = issue
    sites["target_end"] = issue + HOUR
    sites["hour"] = issue.tz_convert("Asia/Kolkata").hour
    return sites


def previous_weather(issue):
    valid = issue + HOUR / 2
    fields = {key + "_previous_day1": unit for key, unit in UNITS.items()}
    params = dict(latitude=",".join(str(lat) for lat, lon in CITIES.values()),
                  longitude=",".join(str(lon) for lat, lon in CITIES.values()),
                  hourly=",".join(fields), wind_speed_unit="ms", timezone="GMT",
                  start_date=str(valid.date()), end_date=str(valid.date()))
    with client() as session:
        response = session.get(URL, params=params, timeout=12)
        response.raise_for_status()
        payload = response.json()
    rows = []
    for city, data in zip(CITIES, payload, strict=True):
        if data["utc_offset_seconds"] or any(data["hourly_units"][k] != u for k, u in fields.items()):
            raise ValueError("Unexpected weather units")
        hourly = data["hourly"]
        i = hourly["time"].index(valid.strftime("%Y-%m-%dT%H:%M"))
        rows.append(dict(city=city, valid_at=valid, **{k: hourly[k][i] for k in fields}))
    return pd.DataFrame(rows).set_index(["city", "valid_at"]).astype(float)


def probabilities(sites, weather):
    suffix = "_2h" if sites.delay.iloc[0] == 2 else ""
    model = Booster(model_file=str(ROOT / f"risk_model{suffix}.txt"))
    inputs = sites.join(weather_features(sites, weather, 1))[model.feature_name()]
    inputs = inputs.dropna(subset=["temperature_2m", "surface_pressure", "wind_east", "wind_north"])
    if inputs.empty:
        return pd.Series(dtype=float), pd.Series(dtype=float)
    logits = model.predict(inputs, raw_score=True, validate_features=True, num_threads=2)
    params = json.loads((ROOT / f"risk_calibration{suffix}.json").read_text())
    x = calibration_inputs(inputs.assign(logit=logits))
    x = x.fillna(dict(zip(x.columns, params["fill"])))
    probability = expit(x @ np.asarray(params["weights"]) + params["intercept"])
    return probability, pd.Series(logits, index=inputs.index)


def station_intervals(sites, weather):
    from .episodes import neighbour_alerts
    from .live_calibration import calibrate
    from .live_model import features, predict
    from .regional import warnings

    rows = sites.rename(columns={"pm": "last_pm", "regional": "region", "probability": "calibrated"})
    rows["cpcb_avg"] = np.nan
    x = features(rows, rows.target_end, weather_features(rows, weather, 1))
    rows[["lower", "estimate", "upper"]] = calibrate(predict(x, 1), rows, 1)
    rows["neighbours"] = warnings(rows, False, True)
    rows["warning"] = neighbour_alerts(rows)
    return rows


def station_risk(db, issue, now, track=False):
    sites = station_inputs(db, issue, now)
    if sites.empty:
        return None
    eligible = sites[sites.pm < HIGH_PM].copy()
    sites["probability"] = np.nan
    sites["logit"] = np.nan
    weather = previous_weather(issue) if not eligible.empty or track else None
    if not eligible.empty:
        sites["probability"], sites["logit"] = probabilities(eligible, weather)
    intervals = None
    if track:
        try:
            intervals = station_intervals(sites, weather)
        except Exception as error:
            print("Station interval tracking unavailable", type(error).__name__)
    stations = []
    for row in sites.itertuples():
        station = dict(name=row.station, point=[row.longitude, row.latitude],
                       delay=row.delay, observed=row.time.isoformat(),
                       expires=(row.time + MAX_AGE).isoformat())
        if row.pm >= HIGH_PM:
            station["measured"] = row.pm
        elif np.isfinite(row.probability):
            station["probability"] = row.probability
        else:
            continue
        if intervals is not None:
            bounds = intervals.loc[row.Index]
            station.update(location_id=int(row.Index), sensor_id=int(row.sensor_id), last_pm=row.pm,
                           lower=round(bounds.lower, 2), upper=round(bounds.upper, 2),
                           warning=bool(bounds.warning))
        stations.append(station)
    return dict(start=issue.isoformat(), end=(issue + HOUR).isoformat(), stations=stations)
