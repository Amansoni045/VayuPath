"""Select one station warning rule per reporting delay, then replay frozen rules."""

import pandas as pd

from .adaptive import HOLDOUT, add_region, rolling, supported_rolling
from .calibrate_live import DELAY
from .evaluation import HIGH_PM
from .features import HOUR
from .regional_history import FRESH, episode_starts


def conditions(rows):
    hour = rows.issue.dt.tz_convert("Asia/Kolkata").dt.hour
    quiet = (hour.between(9, 16) & (rows.last_pm < 200)
             & (rows.region < 150) & (rows.nearby <= 0))
    rising = (rows.nearby >= 10) & ((rows.last_pm >= 175) | (rows.region >= 175))
    return quiet, rising


def alert(rows, tighten, advance):
    quiet, rising = conditions(rows)
    threshold = HIGH_PM + tighten * quiet.astype(int) - advance * rising.astype(int)
    direct = (rows.last_pm >= HIGH_PM) | (rows.estimate >= HIGH_PM)
    return direct | (rows.upper >= threshold)


def select_rule(rows):
    ready = rows.issue + HOUR + DELAY
    past = rows[ready < HOLDOUT]
    severe = past.actual >= HIGH_PM
    best = (0, 0)
    best_score = (0, 0)
    for tighten in (0, 5, 10, 15, 20):
        for advance in (0, 5, 10, 15, 20):
            proposed = alert(past, tighten, advance)
            if (past.baseline & ~proposed & severe).any():
                continue
            saved = (past.baseline & ~severe).sum() - (proposed & ~severe).sum()
            recovered = (~past.baseline & proposed & severe).sum()
            if saved >= 0 and (recovered, saved) > best_score:
                best = (tighten, advance)
                best_score = (recovered, saved)
    return best


def delay_alert(rows, rule):
    if rule == (0, 0):
        return rows.updated
    return alert(rows, *rule)


def compare(rows, period, delay):
    severe = rows.actual >= HIGH_PM
    scores = []
    for name in ["baseline", "updated", "specific"]:
        warning = rows[name]
        scores.append(dict(period=period, delay=delay, rule=name, n=len(rows), severe=severe.sum(),
                           missed=(severe & ~warning).sum(), false=(~severe & warning).sum(),
                           onset=(rows.onset & ~warning).sum(),
                           lost=(severe & rows.baseline & ~warning).sum(),
                           recovered=(severe & ~rows.baseline & warning).sum(),
                           lost_vs_updated=(severe & rows.updated & ~warning).sum(),
                           gained_vs_updated=(severe & ~rows.updated & warning).sum()))
    return scores


def run():
    columns = ["issue", "location_id", "delay", "actual", "last_pm", "nearby",
               "estimate", "upper", "baseline", "neighbours"]
    history = pd.read_csv(FRESH / "historical.csv.gz", parse_dates=["issue"], usecols=columns)
    add_region(history)
    forward = pd.read_csv(FRESH / "forward.csv", parse_dates=["issue"])
    scores = []
    for period, frame in [("history", history), ("forward", forward)]:
        if frame.duplicated(["delay", "issue", "location_id"]).any():
            raise ValueError(f"Duplicate station-hours in {period}")
    matched = forward.groupby(["issue", "location_id"]).delay.transform("size") == 3
    for delay, rows in history.groupby("delay"):
        rows = rows.copy()
        rule = select_rule(rows)
        print(delay, "hour: tighten, advance", rule, flush=True)
        rows["rolling"] = rolling(rows)
        rows["updated"] = supported_rolling(rows)
        rows["specific"] = delay_alert(rows, rule)
        rows["onset"] = rows.index.isin(episode_starts(rows).index)
        later = forward[forward.delay == delay].copy()
        later["specific"] = delay_alert(later, rule)
        for period, group in [("development", rows[rows.issue < HOLDOUT]),
                              ("Oct-Dec", rows[rows.issue >= HOLDOUT]), ("history", rows),
                              ("forward", later), ("matched", later[matched.loc[later.index]])]:
            scores.extend(compare(group, period, delay))
    report = pd.DataFrame(scores).sort_values(["period", "delay"])
    report.to_csv(FRESH / "delay_warnings.csv", index=False)
    print(report.to_string(index=False))


if __name__ == "__main__":
    run()
