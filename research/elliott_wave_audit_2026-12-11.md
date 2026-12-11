# BADANG Trading 5.14 Elliott research audit — 2026-12-11

Scope: read-only source audit and literature review on branch `badang-514-validation`. No production, main, Render, exchange, or order changes. This note is research, not a claim of predictive validity.

## Repository state verified
- Branch head at audit time: `3f49d4b12b3d6f6be7e1d91a44e65b0d7ff83dc1` (2026-11-24).
- Reviewed `badang_analysis_v13.py`, `badang_wave_choice_response_587.py`, `badang_wave_causal_replay_588.py`, and the existing evidence note.
- The causal replay is explicitly research-only and emits `trading_ready=false`; it re-runs the selector on successive candle prefixes. It is not an execution simulator or a forecast-score backtest.
- Latest repository Actions listing included a successful offline test run on a different branch/PR head (`badang-514-validation-ui-bridge`, SHA `32ba4692...`, 2026-12-06). This is NOT evidence that the exact `badang-514-validation` head or its wave-specific tests passed. Do not transfer that green status across refs.

## New code-level findings

### 1. Pivot detector can emit two extrema at the same candle
`pivots()` independently appends a high pivot and a low pivot for the same index. A wide-range/outside candle can be both the unique local maximum and unique local minimum within the radius window. The subsequent same-type compression does not remove this H/L pair because their types differ. This can create a zero-duration leg and distort alternating wave candidates.

Research-safe fix proposal:
- If both H and L qualify at one index, do not invent an intrabar ordering from OHLC alone.
- Either mark the pivot ambiguous and omit it from Elliott sequencing, or retain it as a dual-extreme event that requires lower-timeframe data to order.
- Add a regression test with a single outside candle that is the unique high and low in the centered window; assert no same-index sequential leg is generated.
- Keep the raw OHLC event for auditability.

### 2. Impulse candidate is only a six-extrema geometry check
`wave_candidates()` checks alternating directions, wave-2 origin, wave-3-not-shortest, and wave-4/wave-1 price territory using six pivots. It does not verify the nested 5-3-5-3-5 subdivision. Therefore it is a *structurally screened five-swing candidate*, not a completed Elliott impulse count.

### 3. Generic ABC candidate does not classify zigzag or flat
The three-leg branch tests alternating signs and B/A, C/A length bands. It does not verify A and C as motive/diagonal five-subdivisions or B as a corrective three-subdivision. It cannot safely label the candidate as zigzag, flat, expanded flat, running flat, triangle, or combination.

### 4. Candidate selection and invalidation semantics
`wave_choice_response_587.py` correctly preserves candidates and explicitly labels its level as `structural_reference_only`, with `invalidation_rule_verified=false`. Do not convert that reference pivot into an automatic stop or claim it is a pattern-specific invalidation. A genuine invalidation must be tied to a fully specified count, degree, subtype, and price extreme.

### 5. Causal replay limitations
`badang_wave_causal_replay_588.py` passes successively longer prefixes to the selector. This is a useful prefix-causality diagnostic. It still lacks:
- outcome labels at pre-registered forward horizons;
- deduplication/embargo for overlapping observations;
- walk-forward calibration and untouched holdout;
- fee, spread, slippage, funding, and execution assumptions;
- regime-stratified precision, calibration, net expectancy, and drawdown.
A count of repeated snapshots is not an independent trade sample.

## Theory: consensus versus disputed interpretation

### Relatively stable conventional structural rules
- Ordinary impulse: wave 2 cannot move beyond the origin of wave 1; wave 3 cannot be the shortest of waves 1, 3, and 5; wave 4 normally does not overlap wave 1 territory.
- Diagonal is a separate motive form; overlap is permitted in its conventional description and it should not be forced through ordinary-impulse wave-4 rules.
- Zigzag is conventionally 5-3-5; flat 3-3-5; triangle 3-3-3-3-3; combinations join corrective structures with X waves.
- Fibonacci relationships, alternation, channeling, volume and momentum divergence are guidelines/evidence, not universal hard rules or probability guarantees.

### Explicit source disagreement
- Elliott Wave International describes diagonals generally as 3-3-3-3-3, while acknowledging rare leading-diagonal examples that can be labeled 5-3-5-3-5 and says the strict definition is unsettled. Store rulebook/version with each candidate; do not silently merge conventions.
- Later textbooks and practitioner guides differ in the allowed internal structure of leading diagonals. Treat as alternative source-specific hypotheses, not a single fact.
- Modern detailed pattern taxonomy should not be attributed verbatim to R.N. Elliott's 1938 work unless the primary text supports the exact rule. `Nature's Law` is 1946; Frost & Prechter is a later systematization.

## Source review
1. R. N. Elliott, *Nature's Law* (1946), accessible scanned/collected-work source: https://sacredscienceinstitute.com/EZ/ssi/ssi/SamplePages/sb_6_elliot_collected-work.pdf . This scan identifies the author and 1946 copyright; it is not a substitute for checking every claim against the 1938 primary text.
2. Vantuch, Zelinka & Vasant (2018), “An algorithm for Elliott Waves pattern detection,” *Intelligent Decision Technologies* 12(1), 15–24, DOI https://doi.org/10.3233/IDT-170319 . The abstract reports >70% trend prediction in its study setup using incomplete patterns and RF/SVM. It is a specific historical dataset/model result, not independently reproduced BTC/ETH net profitability.
3. EWI diagonal discussion: https://www.elliottwave.com/waveopedia/elliott-wave-pattern-diagonals/ . Useful for its own convention and explicit uncertainty on leading-diagonal internals; practitioner-source evidence, not peer-reviewed validation.
4. Hudson & Urquhart (2021), “Technical Trading and Cryptocurrencies,” *Annals of Operations Research* 297, 191–220, DOI https://doi.org/10.1007/s10479-019-03357-1 . Broad technical-rule study; the authors report no Bitcoin predictability in their out-of-sample period, despite stronger in-sample findings across rule classes.
5. “Testing the Applicability of the Technical Trading Strategy in the Cryptocurrency Market” (2023): https://pubs.sciepub.com/jfe/11/4/2/index.html . Reports that previously profitable approaches generally failed in a later out-of-sample period, particularly after data-snooping adjustment. Not Elliott-specific, but relevant to validation discipline.

## Priority research implementation sequence
1. Add outside-bar dual-extreme ambiguity test; avoid false intrabar ordering.
2. Represent candidate lifecycle: `unconfirmed -> structurally_possible -> subdivision_verified -> invalidated`; keep `structural_reference` separate from `pattern_invalidation` and risk stop.
3. Add degree-aware nested pivot trees and store pivot observable time separately from pivot event time.
4. Add subtype-specific classifiers: impulse, leading/ending diagonal with selectable source convention, zigzag, flat variants, triangle, W-X-Y and W-X-Y-X-Z.
5. Require internal subdivision evidence before calling a pattern completed; keep multiple counts and score rule violations separately from soft guidelines.
6. Use RSI/MACD/ADX, ATR, VWAP, volume, OI/CVD only as corroborating or contradicting evidence. Missing OI/CVD must be marked unavailable, not neutral/positive.
7. Freeze definitions before chronological walk-forward tests; hold out later BTC and ETH periods separately; embargo overlapping horizons; include realistic taker/maker fees, spread, slippage and funding; compare no-wave and simple EMA/RSI baselines.
8. Do not claim accuracy, profitability, or trading readiness until independently measured and reproducible.

## Status
- Source audit and literature cross-check: completed for this run.
- New source code/tests: not changed in this run; findings documented only.
- Independent Bitget replay with outcome scoring and costs: not performed.
- Main, Render production, exchange connection, and order logic: untouched.
- Existing scheduled validation automation: not modified.
