"""Replay adaptive one-hour alerts on saved out-of-sample station predictions."""

import pandas as pd

from .evaluation import HIGH_PM
from .calibrate_live import DELAY
from .features import HOUR, hourly_panels, load_air
from .regional_history import ROOT, DECEMBER, FRESH, episode_starts
from .regional import warnings

HOLDOUT = pd.Timestamp("2026-10-01", tz="UTC")


def add_region(rows):
    rows["region"] = float("nan")
    for root in (ROOT, DECEMBER):
        frame, _ = load_air(root)
        history, _ = hourly_panels(frame)
        median = history.median(axis=1).where(history.count(axis=1) >= 10)
        for delay in rows.delay.unique():
            mask = (rows.delay == delay) & rows.issue.isin(history.index)
            rows.loc[mask, "region"] = rows.loc[mask, "issue"].map(median.shift(int(delay)))


def adaptive(rows, evening=False):
    low = (rows.region < 175) & (rows.last_pm < 175) & (rows.nearby < 10)
    high = ((rows.region >= 175) | (rows.last_pm >= 175)) & (rows.nearby >= 0)
    if evening:
        peak = rows.issue.dt.tz_convert("Asia/Kolkata").dt.hour.between(17, 22)
        low = low & ~peak
        high = peak & (rows.nearby >= 0)
    shift = 10 * (high.astype(int) - low.astype(int))
    return warnings(rows.assign(upper=rows.upper + shift), False, True)


def guarded(rows):
    hour = rows.issue.dt.tz_convert("Asia/Kolkata").dt.hour
    quiet = (hour.between(9, 16) & (rows.last_pm < 200)
             & (rows.region < 150) & (rows.nearby <= 0))
    return warnings(rows, False, True, extra_threshold=20 * quiet.astype(int))


def rolling(rows, strict=False):
    hour = rows.issue.dt.tz_convert("Asia/Kolkata").dt.hour
    climbing = hour.between(17, 22) & (rows.nearby >= 0)
    quiet = hour.between(9, 16) & (rows.nearby < 10) & (rows.last_pm < 200)
    day = rows.issue.dt.floor("D")
    ready = (rows.issue + HOUR + DELAY).dt.floor("D")
    severe = rows.actual >= HIGH_PM
    starts = rows.index.isin(episode_starts(rows).index)
    base = rows.neighbours
    best = base.copy()
    best_gain = pd.Series(0, index=rows.index)
    for tighten in (5, 10, 20):
        for relax in ([0] if strict else [0, 5, 10, 20]):
            shift = relax * climbing.astype(int) - tighten * quiet.astype(int)
            alert = warnings(rows.assign(upper=rows.upper + shift), False, True)
            delta = base.astype(int) - alert.astype(int)
            changes = pd.DataFrame(dict(saved=delta * ~severe, missed=delta * severe,
                                        onset=delta * starts))
            daily = changes.groupby(ready).sum().reindex(pd.date_range(day.min(), day.max()), fill_value=0)
            past = daily.sort_index().rolling("30D", closed="left").sum()
            safe = (past.missed <= 0) & (past.onset <= 0)
            if strict:
                safe &= past.saved >= 20
            gain = day.map(past.saved.where(safe, 0))
            better = gain > best_gain
            best.loc[better] = alert[better]
            best_gain.loc[better] = gain[better]
    return best


def supported_rolling(rows):
    hour = rows.issue.dt.tz_convert("Asia/Kolkata").dt.hour
    daytime = hour.between(9, 16) & (rows.nearby < 10) & (rows.last_pm < 200)
    tighter = warnings(rows, False, True, extra_threshold=20)
    borderline = daytime & rows.neighbours & ~tighter
    ready = (rows.issue + HOUR + DELAY).dt.floor("D")
    day = rows.issue.dt.floor("D")
    calendar = pd.date_range(day.min(), day.max())
    daily = borderline.groupby(ready).sum().reindex(calendar, fill_value=0)
    support = day.map(daily.rolling("30D", closed="left").sum()).fillna(0)
    keep = rows["rolling"] | (borderline & (support < 50))
    return keep & (~rows.neighbours | guarded(rows))


def compare(rows):
    severe = rows.actual >= HIGH_PM
    start = episode_starts(rows)
    results = []
    for name in ["baseline", "neighbours", "levels", "evening", "rolling", "strict", "guarded", "supported"]:
        alert = rows[name]
        results.append(dict(rule=name, missed=(severe & ~alert).sum(), false_alarms=(~severe & alert).sum(),
                            onset_missed=(~start[name]).sum(),
                            lost=(severe & rows.neighbours & ~alert).sum(),
                            recovered=(severe & ~rows.neighbours & alert).sum()))
    return pd.DataFrame(results)


def run():
    columns = ["location_id", "issue", "actual", "last_pm", "upper", "estimate",
               "nearby", "neighbours", "delay", "baseline"]
    rows = pd.read_csv(FRESH / "historical.csv.gz", parse_dates=["issue"], usecols=columns)
    add_region(rows)
    summaries = []
    for delay, sample in rows.groupby("delay"):
        sample = sample.copy()
        sample["levels"] = adaptive(sample)
        sample["evening"] = adaptive(sample, evening=True)
        sample["rolling"] = rolling(sample)
        sample["strict"] = rolling(sample, strict=True)
        sample["guarded"] = guarded(sample)
        sample["supported"] = supported_rolling(sample)
        changed = sample[sample["rolling"] != sample.supported]
        changed.to_csv(FRESH / f"changed_{delay}h.csv", index=False)
        for name, group in [("development", sample[sample.issue < HOLDOUT]),
                            ("test", sample[sample.issue >= HOLDOUT]), ("all", sample)]:
            table = compare(group).assign(period=name, delay=delay, n=len(group))
            summaries.append(table)
            if delay == 2 or name == "test":
                print(table.to_string(index=False))
    pd.concat(summaries).to_csv(FRESH / "adaptive.csv", index=False)


if __name__ == "__main__":
    run()
