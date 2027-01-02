# 5.56 — chained 12h / 24h swing verification
Read-only continuation of the frozen 5.51 cohort and the completed actual 5.54 4h evidence. No scoring, UI, order or production changes. The same 10 symbols and same time cluster are reused; nested horizons are not independent observations.

- At explicit stage 12, request only up to the 12h boundary, never the 24h boundary. At 24, require a previously saved 12h archive and its separately recorded SHA256.
- Time gate: 12h closes Jan 2 2027 08:00 KST; 24h closes Jan 2 20:00 KST. Before maturity no market requests. 12h live capture window ends when 24h matures; 24h only after maturity. Source timestamps and completion are retained.
- Exact 1h / 30m grids, cross-check OHLC and base volume, previous archived 4h/12h exact prefixes. Missing data, revision, price/volume mismatch or unverified parent exclude the symbol from evidence, without deleting its quality record. No denominator inflation. Explicit duplicate rejection.
- Original 4h compressed hash and canonical digest pinned. Every stage recomputed from raw normalized source and fixed predictors; no file overwrite. Pin the 12h compressed file from verified actual artifact before 24h use.
- Direction metrics compare pre-existing EMA, pullback and simple baselines, on same eligible observations. Excursion and wave touches are diagnostic, not realized P&L. No OI/CVD inference.
- Push triggers *offline only*. After maturity, explicitly dispatch workflow with stage 12; verify artifact and archive as research_data/swing_follow_556_12h.json.gz. Record its SHA256 externally. At 24h, dispatch stage 24 with the committed archive's hash. Do not rerun collection after an archive exists. An incomplete artifact is evidence of data quality failure; investigate, do not silently replace it.
- 12h and 24h actual outcomes remain pending at implementation time. Single-cluster results must not calibrate live scores.
