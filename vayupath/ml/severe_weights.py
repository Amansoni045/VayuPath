"""Cost-sensitive severe-event replays. No live models are changed."""

import numpy as np
import pandas as pd

from .severe import DELAY, HIGH_PM, HORIZONS, TRAIN, examples, new_classifier
from .severe_calibration import FEBRUARY, JANUARY, MARCH, Window, baseline, fit, rank_alerts, signals, station_risk, utc

APRIL = Window(TRAIN.parent / "april_replay", utc("2026-03-01"), utc("2026-03-16"),
               utc("2026-04-01"), utc("2026-05-01"))
WINDOWS = [JANUARY, FEBRUARY, MARCH, APRIL]
OUTPUT = TRAIN.parent / "severe_weights"


def weights(train):
    severe = train.actual >= HIGH_PM
    onset = severe & (train.last_pm < HIGH_PM)
    if not severe.any() or severe.all():
        raise ValueError("Training needs both classes")
    ratio = (~severe).sum() / severe.sum()
    return {
        "unweighted": np.ones(len(train)),
        "balanced": np.where(severe, ratio, 1.0),
        "cost_sensitive": np.where(severe, np.sqrt(ratio), 1.0),
        "onset_weighted": np.where(onset, 8., np.where(severe, 2., 1.)),
    }


def prepare(horizon):
    rows, _, x = examples(TRAIN, horizon, include_unlabelled=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for window in WINDOWS:
        mask = (rows.target_end + DELAY < window.calibrate) & rows.actual.notna()
        train = rows.loc[mask]
        selection = (rows.issue >= window.calibrate) & (rows.target_end < window.end)
        test = rows.loc[selection].copy()
        severe = train.actual >= HIGH_PM
        print(window.test.month, horizon, "train", len(train), "severe", severe.sum(),
              "new", (severe & (train.last_pm < HIGH_PM)).sum(), flush=True)
        for name, weight in weights(train).items():
            classifier = new_classifier()
            classifier.fit(x.loc[mask], severe, sample_weight=weight)
            test[name] = classifier.predict(x.loc[selection], raw_score=True)
        for col in ["near0", "ncr0", "change", "regional_change", "hour_sin", "hour_cos"]:
            test[col] = x.loc[selection, col]
        test.to_csv(OUTPUT / f"{window.test.month}-{horizon}.csv", index=False)


def ranked(rows, window, name, risk):
    x = signals(rows.assign(logit=rows[name]))
    ready = rows.target_end + DELAY
    known = rows.actual.notna() & (ready < window.test)
    model = fit(rows, x, known)
    batch = rows[rows.issue >= window.test]
    current = x.loc[batch.index]
    alerts = rank_alerts(batch, model.decision_function(current), risk)
    return alerts, model.predict_proba(current)[:, 1]


def extra_alerts(rows, window, name, fraction=0.025):
    # Use only earlier negatives to set the extra false-alarm budget.
    ready = rows.target_end + DELAY
    tuning = rows[(rows.issue >= window.tune) & (ready < window.test) & (rows.actual < HIGH_PM)]
    budget = int(tuning.old_alert.sum() * fraction)
    eligible = tuning[(tuning.last_pm < HIGH_PM) & ~tuning.old_alert]
    if not budget or eligible.empty:
        return pd.Series(False, index=rows.index)
    cutoff = eligible[name].nlargest(budget).min()
    return (rows.last_pm < HIGH_PM) & (rows[name] >= cutoff)


def evaluate(window, horizon):
    rows = pd.read_csv(OUTPUT / f"{window.test.month}-{horizon}.csv", parse_dates=["issue", "target_end"])
    rows["logit"] = rows.unweighted
    rows["before"], rows["old_alert"] = baseline(rows, window)
    ready = rows.target_end + DELAY
    risk = station_risk(rows[(ready < window.test) & rows.actual.notna()])
    test = rows[rows.issue >= window.test].copy()
    test["previous"] = test.old_alert
    if horizon == 6:
        x = signals(rows)
        for day, batch in test.groupby(test.issue.dt.floor("D")):
            past = (ready < day) & rows.actual.notna()
            model = fit(rows, x, past)
            priority = model.decision_function(x.loc[batch.index])
            test.loc[batch.index, "previous"] = rank_alerts(batch, priority, risk)

    predictions = {"previous": test.previous}
    for name in ["unweighted", "balanced", "cost_sensitive", "onset_weighted"]:
        alerts, probability = ranked(rows, window, name, risk)
        predictions[name] = alerts.where(test.last_pm < HIGH_PM, test.previous)
        predictions[name + "_extra"] = test.previous | ((test.last_pm < HIGH_PM) & (probability >= 0.5))
        for suffix, fraction in [("_budget", 0.025), ("_original_budget", 0.05)]:
            independent = extra_alerts(rows, window, name, fraction).loc[test.index]
            predictions[name + suffix] = test.previous | independent

    # Assign all alerts before checking which stations eventually reported.
    known = test.actual.notna()
    actual = test.actual >= HIGH_PM
    onset = actual & (test.last_pm < HIGH_PM)
    results = []
    for name, alerts in predictions.items():
        results.append(dict(month=window.test.month, horizon=horizon, model=name,
                            n=known.sum(), severe=actual.sum(), spikes=onset.sum(),
                            missed_spikes=(onset & ~alerts).sum(), misses=(actual & ~alerts).sum(),
                            false_alarms=(known & ~actual & alerts).sum(),
                            recovered=(onset & ~test.previous & alerts).sum(),
                            lost=(onset & test.previous & ~alerts).sum()))
    return pd.DataFrame(results)


def score(windows):
    results = pd.concat([evaluate(w, h) for w in windows for h in HORIZONS], ignore_index=True)
    for month, group in results.groupby("month"):
        group.to_csv(OUTPUT / f"results_{month}.csv", index=False)
    totals = results.drop(columns=["month", "horizon"]).groupby("model").sum()
    totals["recall"] = 1 - totals.missed_spikes / totals.spikes
    totals["within_limit"] = totals.false_alarms <= 1.05 * totals.loc["previous", "false_alarms"]
    print(totals.round(4).to_string())


if __name__ == "__main__":
    for horizon in HORIZONS:
        prepare(horizon)
    score(WINDOWS[:3])
    score([APRIL])
