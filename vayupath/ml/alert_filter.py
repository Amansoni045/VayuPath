"""Select conservative range-warning cutoffs on earlier winters and replay later months."""

import pandas as pd

from .winter_weights import HIGH_PM, OUTPUT, score

CUTOFFS = (0.01, 0.02, 0.025, 0.03, 0.04, 0.05, 0.075, 0.10, 0.15, 0.20)
START = pd.Timestamp("2026-10-01", tz="UTC")


def range_alerts(rows):
    return (rows.guarded & rows.specific & (rows.last_pm < HIGH_PM)
            & (rows.estimate < HIGH_PM))


def filter_alerts(rows, default, daytime):
    threshold = pd.Series(default, index=rows.index, dtype=float)
    threshold.loc[rows.hour.between(10, 16)] = daytime
    return rows.guarded & ~(range_alerts(rows) & (rows.calibrated < threshold))


def select_limits(past):
    if past.empty or past.target_end.max() >= START or past.actual.isna().any():
        raise ValueError("Use earlier labelled station-hours only")
    severe = past.actual >= HIGH_PM
    best = (0, 0)
    saved = 0
    for default in CUTOFFS:
        for daytime in CUTOFFS:
            if daytime < default:
                continue
            removed = past.guarded & ~filter_alerts(past, default, daytime)
            if not (severe & removed).any() and removed.sum() > saved:
                best = default, daytime
                saved = removed.sum()
    return best


def load_scores(names):
    rows = pd.concat([pd.read_csv(OUTPUT / f"{name}_calibrated.csv",
                                  parse_dates=["issue", "target_end"]) for name in names], ignore_index=True)
    if rows.duplicated(["location_id", "issue"]).any():
        raise ValueError("Duplicate station-hour")
    return rows


def run():
    prior = load_scores(["2025-11-03", "2026-01-01"])
    limits = select_limits(prior)
    print("Selected cutoffs", limits)
    test = load_scores(["2026-10_forward", "2026-11_forward"])
    if test.issue.min() < START:
        raise ValueError("Evaluation window overlaps development")
    test["filtered"] = filter_alerts(test, *limits)
    test["aggressive"] = filter_alerts(test, limits[0], 0.10)
    results = []
    for month, sample in [*test.groupby(test.issue.dt.month), ("total", test)]:
        for name in ["guarded", "filtered", "aggressive"]:
            metrics = score(sample, sample[name], sample.guarded)
            results.append(dict(month=month, method=name, **metrics))
    report = pd.DataFrame(results)
    print(report.to_string(index=False))
    report.to_csv(OUTPUT / "filter_results.csv", index=False)
    test[test.guarded != test.filtered].to_csv(OUTPUT / "suppressed.csv", index=False)


if __name__ == "__main__":
    run()
