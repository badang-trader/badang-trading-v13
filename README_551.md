# BADANG 5.51 — pre-outcome swing ledger

Read-only research. No changes to live scores, signals, entry conditions, UI, automated orders, or infrastructure.

The complete 10-symbol universe is frozen using Bitget public history at the last 1H cutoff, with 260 exact closed 1H, 4H and 1D candles each. The freeze must finish and be committed before the first future candle opens; all 4-, 12-, and 24-hour outcomes share that start. Exact normalized source input is retained (in contrast to 5.50's source hashes alone). Test rejects modified records, missing bars, premature follow-up, late freeze, and higher-frame wave invalidation already crossed on newer closed hourly candles.

Record 5.50 alignment plus EMA50 slope, RSI/MACD trend as in 5.44, unsigned volume ratio, distance to closest 1H confirmed directional obstacle (1 ATR split), and active/ambiguous 4.27 wave hypotheses; OI/CVD explicitly not captured. Compare these groups without selecting only favorable observations. Wave boundary touches are not stop executions. Direction matches and price excursion are not trade returns. One simultaneous cohort is one time cluster, not ten independent time samples.

Follow from the exact committed freeze, before no deadline and without rewriting it:
```sh
python research_swing_prospective_551.py --follow research_data/<frozen-file>.json.gz --out <new-follow-file>.json.gz
```
Only due horizons are fetched. The follow artifact contains exact post-window OHLCV and separately counts missing/pending, no profit claims. Collect new nonoverlapping day/time cohorts and compare long/short market regimes before considering any score updates.
