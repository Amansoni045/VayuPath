"""Replay per-station warning episodes without altering hourly forecasts."""

from pathlib import Path

import pandas as pd
from scipy.special import expit

from .alert_filter import filter_alerts, guarded, refine
from .evaluation import HIGH_PM
from .features import HOUR

OUTPUT = Path("data/winter_weights")

CLEAR_HOURS = 3


def notification_ids(rows):
    if rows.duplicated(["location_id", "issue"]).any():
        raise ValueError("Duplicate station-hour")
    ordered = rows.sort_values(["location_id", "issue"])
    ids = []
    previous = None
    active = False
    episode = 0
    clear = 0
    for row in ordered.itertuples():
        if previous != (row.location_id, row.issue - HOUR):
            active = False
            clear = 0
        if row.warning:
            if not active:
                episode += 1
            active = True
            clear = 0
        elif active:
            clear = clear + 1 if row.last_pm < HIGH_PM else 0
            if clear >= CLEAR_HOURS:
                active = False
        ids.append(episode if row.warning else 0)
        previous = (row.location_id, row.issue)
    return pd.Series(ids, index=ordered.index).reindex(rows.index)


def replay(rows, warning):
    data = rows.assign(warning=warning).sort_values(["location_id", "issue"]).reset_index(drop=True)
    data["episode"] = notification_ids(data[["location_id", "issue", "last_pm", "warning"]])
    data["notify"] = data.warning & ~data.episode.duplicated()
    data["severe"] = data.actual >= HIGH_PM
    station = data.groupby("location_id")
    data["crossing"] = (data.severe & station.issue.diff().eq(HOUR)
                        & station.actual.shift().lt(HIGH_PM))
    start = data.severe.copy()
    for lag in range(1, CLEAR_HOURS + 1):
        start &= station.actual.shift(lag).lt(HIGH_PM) & station.issue.diff(lag).eq(lag * HOUR)
    data["start"] = start
    return data


def metrics(data):
    episodes = data[data.warning].groupby("episode").severe.any()
    counts = dict(hours=len(data), severe=data.severe.sum(), alerts=data.warning.sum(),
                  false_hours=(data.warning & ~data.severe).sum(),
                  missed_hours=(~data.warning & data.severe).sum(),
                  notifications=data.notify.sum(), false_notifications=(data.notify & ~data.severe).sum(),
                  false_episodes=(~episodes).sum())
    for name in ["crossing", "start"]:
        event = data[name]
        counts[name] = event.sum()
        counts[name + "_missed"] = (event & ~data.warning).sum()
        counts[name + "_suppressed"] = (event & data.warning & ~data.notify).sum()
    return counts


HOLDOUT_START = pd.Timestamp("2027-01-01", tz="Asia/Kolkata")
HOLDOUT_END = pd.Timestamp("2027-02-01", tz="Asia/Kolkata")


def development_rows(rows):
    return rows[(rows.issue < HOLDOUT_START) & (rows.target_end < HOLDOUT_START)].copy()


def neighbour_alerts(rows):
    inputs = rows.assign(specific=rows.neighbours, risk=expit(rows.logit))
    original = refine(inputs)
    keep = guarded(inputs, original, inputs.calibrated)
    return filter_alerts(inputs.assign(guarded=keep), 0.025, 0.05)


def event_metrics(data):
    truth = data[["location_id", "issue"]].assign(last_pm=data.actual, warning=data.severe)
    actual_ids = notification_ids(truth)
    matched_alerts = set()
    matched_events = set()
    hits = data.warning & data.severe
    for alert, event in zip(data.episode[hits], actual_ids[hits]):
        if alert not in matched_alerts and event not in matched_events:
            matched_alerts.add(alert)
            matched_events.add(event)

    total = actual_ids[actual_ids > 0].nunique()
    alerts = int(data.notify.sum())
    detected = len(matched_events)
    starts = data.start
    return dict(observed_episodes=total, detected=detected, missed=total - detected,
                notifications=alerts, unmatched_alerts=alerts - detected,
                precision=detected / alerts if alerts else None,
                recall=detected / total if total else None,
                confirmed_starts=int(starts.sum()),
                start_warning=int((starts & data.warning).sum()),
                start_notification=int((starts & data.notify).sum()),
                start_missed=int((starts & ~data.warning).sum()))


def load_scores(names):
    rows = pd.concat([pd.read_csv(OUTPUT / f"{name}_calibrated.csv",
                                  parse_dates=["issue", "target_end"]) for name in names], ignore_index=True)
    if rows.duplicated(["location_id", "issue"]).any():
        raise ValueError("Duplicate station-hour")
    return rows


def run():
    rows = development_rows(load_scores(["2026-10_forward", "2026-11_forward"]))
    if rows.empty or rows[["actual", "last_pm", "issue"]].isna().any().any():
        raise ValueError("Replay requires labelled station-hours with reported PM")
    results = {}
    diagnostics = {}
    for name, warning in [("persistence", rows.last_pm >= HIGH_PM),
                          ("neighbours", rows.neighbours),
                          ("neighbour_filtered", neighbour_alerts(rows))]:
        data = replay(rows, warning)
        results[name] = event_metrics(data)
        diagnostics[name] = metrics(data)
        data[["location_id", "issue", "actual", "warning", "episode", "notify", "crossing", "start"]].to_csv(
            OUTPUT / f"{name}_episodes.csv", index=False)
    report = pd.DataFrame(results)
    print(report.to_string())
    report.to_csv(OUTPUT / "episode_metrics.csv")
    pd.DataFrame(diagnostics).to_csv(OUTPUT / "hourly_diagnostics.csv")


if __name__ == "__main__":
    run()
