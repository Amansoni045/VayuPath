"""Forward replay of unchanged alert rules after the original December cutoff."""

import pandas as pd

from .adaptive import rolling, supported_rolling
from .evaluation import HIGH_PM
from .features import HOUR, hourly_panels, load_air
from .regional_history import DECEMBER, FRESH, episode_starts, evaluate, prepare_inputs
from .weather import load_weather


def new_predictions():
    frame, meta = load_air(DECEMBER)
    recent, sites = load_air(FRESH)
    cutoff = frame.end.max()
    combined = pd.concat([frame, recent[recent.end > cutoff]], ignore_index=True)
    weather = pd.concat([load_weather(DECEMBER), load_weather(FRESH)])
    weather = weather[~weather.index.duplicated(keep="last")]
    rows, x = prepare_inputs(combined, meta.combine_first(sites), weather)
    start = pd.Timestamp("2026-12-08", tz="UTC")
    scores = evaluate(rows, x, start, rows.issue.max() + HOUR, frozen=True)
    fresh = scores[scores.target_end > cutoff].copy()
    history, _ = hourly_panels(combined)
    median = history.median(axis=1).where(history.count(axis=1) >= 10)
    fresh["region"] = (fresh.issue - fresh.delay * HOUR).map(median)
    return fresh


def replay():
    fresh = new_predictions()
    columns = ["issue", "location_id", "delay", "actual", "last_pm", "nearby",
               "estimate", "upper", "baseline", "neighbours"]
    past = pd.read_csv(FRESH / "historical.csv.gz", parse_dates=["issue"], usecols=columns)
    if past.issue.max() >= fresh.issue.min():
        raise ValueError("Overlapping validation dates")
    warmup = past[past.issue >= fresh.issue.min() - 32 * 24 * HOUR]
    combined = pd.concat([warmup, fresh], ignore_index=True)
    results = []
    for delay, sample in combined.groupby("delay"):
        sample = sample.copy()
        sample["rolling"] = rolling(sample)
        sample["updated"] = supported_rolling(sample)
        sample["onset"] = sample.index.isin(episode_starts(sample).index)
        results.append(sample[sample.issue >= fresh.issue.min()])
    return pd.concat(results, ignore_index=True)


def report(rows):
    for delay, group in rows.groupby("delay"):
        severe = group.actual >= HIGH_PM
        print(delay, len(group), "severe", severe.sum(), "onsets", group.onset.sum(),
              "cities", group.city.nunique(), "issues", group.issue.nunique())
        for name in ["baseline", "neighbours", "rolling", "updated"]:
            alert = group[name]
            print(name, "miss", (severe & ~alert).sum(), "false", (~severe & alert).sum(),
                  "missed onset", (group.onset & ~alert).sum())
        print("changed", (group.updated != group["rolling"]).sum(),
              "lost", (severe & group["rolling"] & ~group.updated).sum())


if __name__ == "__main__":
    rows = replay()
    rows.to_csv(FRESH / "forward.csv", index=False)
    print(rows.issue.min(), rows.issue.max())
    report(rows)
    keys = ["issue", "location_id"]
    if rows.duplicated(keys + ["delay"]).any():
        raise ValueError("Duplicate station-hour")
    print("Matched across all delays")
    report(rows[rows.groupby(keys).delay.transform("size") == 3])
