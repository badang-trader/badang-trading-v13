# 5.54 — First due 5.51 outcome checkpoint

Do not change the previously committed 5.51 predictor data. Pin the exact compressed file and canonical digest; recalculate the frozen features before access. Follow only the 4h horizon, at or after Jan 2 00:00 KST and before the next maturity (08:00 KST). Fail before network access outside this stage. No score, order, or UI changes.

Read exact Bitget 1H and 30m closed outcomes, only up to the 4h endpoint. Reconstruct each 1H OHLC from consecutive 30m rows; reject price mismatches from accuracy calculations; report base-volume discrepancies separately (relative tolerance 1e-9, absolute 1e-8). Keep both normalized input series, hashes, observation time, full original 5.51 output and explicit missing cases. Verify timestamps, outcomes, frozen groups, counts, metrics and outer digest offline. No claim of independently authenticated exchange data.

Report all preregistered 5.51 results. Descriptive rule comparisons derived from pre-existing 5.52 code and already committed frozen predictors (not a newly separately frozen prediction). Same directional EMA/pullback cases for comparisons, neutral or missing separately counted. Also compare simple opposite EMA, preceding four hours' price direction, and unconditional directions. One date/observation cluster only; not trade returns, calibration, or proof of forecasting ability. Later 12h/24h outcomes remain untouched.

```sh
python research_swing_follow_554.py --frozen research_data/swing_prospective_551_20270101T1000Z.json.gz --out evidence554/swing_follow_554_4h.json.gz
python research_swing_follow_554.py --frozen research_data/swing_prospective_551_20270101T1000Z.json.gz --verify evidence554/swing_follow_554_4h.json.gz
```
