# Lesson 1 · What did we know at prediction time?

Imagine a commuter asking at 09:10 IST whether to leave at 10:00. A future model needs both the latest available pollution information and a weather forecast for the trip. When we evaluate that decision months later, we must reconstruct what the app knew at 09:10.

## Trace one synthetic reading

Open [the tests](../tests/test_quality.py) and find `CPCB_ROW`. The example is fictional.

| Field | Example | Meaning |
| --- | --- | --- |
| station | Example | Temporary name within Delhi |
| last_update | 01-01-2026 09:00:00 | Source update time, assumed IST |
| pollutant_id | PM2.5 | Particle category |
| pollutant_avg | "120" | Text representing the provider's reported average |

1. [air_snapshot](../vayupath/sources.py) asks for one city and pollutant. If the provider splits the response across pages, the offset advances by the number of rows received.
2. [clean_air](../vayupath/quality.py) checks the city and pollutant again. It converts 09:00 IST to 03:30 UTC, then parses "120" as 120.0. The example fetch is at 03:40 UTC, so the update is ten minutes old.
3. Pass the row twice on paper. The first copy adds the station and update time to the `seen` set. The second increments the duplicate counter. Within one batch the first valid copy wins, even if the second value differs. Both remain in the raw snapshot.
4. [save](../vayupath/collect.py) inserts the snapshot and its accepted rows in one transaction. A failed child insert rolls back the parent too. A separate weather failure leaves an already committed air snapshot intact.

**Why keep the raw row?** If we later discover the average covers a different period, we can inspect the original fields and rebuild the cleaned dataset. Calling 120 an hourly concentration now could make the training target wrong.

## Three clocks to keep separate

| Clock | Question |
| --- | --- |
| updated_at | When did the pollution source say it updated? |
| fetched_at | When did our collector receive the data? |
| valid_at | Which future hour does a weather prediction describe? |

The database also stores a UTC hour called slot to group retries. Never use slot to infer availability. A job starting at 09:10 may finish fetching at 09:12. A model making a decision at 09:10 cannot use that response. For deployment we should also log when processed features become ready.

Suppose two weather forecasts predict wind at 10:00 IST. The copy collected at 09:05 predicts 2 m/s. The one collected at 09:45 predicts 5 m/s. Only the first is eligible for the 09:10 decision. Using the second would leak future information even though both rows have the same valid time.

Here is the lookup for that example. Read it from the WHERE clause up to the SELECT list.

```sql
SELECT s.fetched_at, w.valid_at, w.variables
FROM weather_forecasts AS w
JOIN snapshots AS s ON s.id = w.snapshot_id
WHERE s.city = 'Delhi'
  AND s.fetched_at <= TIMESTAMPTZ '2026-01-01 09:10:00+05:30'
  AND w.valid_at = TIMESTAMPTZ '2026-01-01 10:00:00+05:30'
ORDER BY s.fetched_at DESC
LIMIT 1;
```

If no eligible forecast exists, record missing weather. Backfilling with the actual wind measured at 10:00 would make an offline comparison unfair.

## What can still go wrong?

- A sensor can repeat yesterday's value. The report counts stale updates but does not detect stuck sensors with fresh timestamps.
- Repeated source updates appear in multiple snapshots. The [first_seen_air view](../sql/schema.sql) keeps the earliest accepted copy per city, station and update time. Station renames still need a registry.
- A batch with no usable rows logs a failure and saves nothing so a retry can succeed. Its rejected payload is lost. Partially valid air batches retain rejected rows in raw JSON.
- A retry in the same UTC slot preserves the first successful batch. This protects history but can delay corrections until the next slot.

## Check your understanding

1. Why does the test accept zero and reject "NA"? What would happen to a daily mean if missing values became zero?
2. If a station updated at 09:00 and the collector first received it at 09:14, can a 09:10 backtest use it?
3. Why might a model trained on a rolling 24-hour average look unusually accurate at a one-hour horizon?

**Answer key.** Zero is a numeric report. Replacing missing observations with zero biases a positive mean downward. The 09:14 reading arrived too late. Adjacent 24-hour windows share 23 hours of observations, so even persistence may look strong while hiding rapid changes in the air.
