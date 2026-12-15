# 2026-12-15 Elliott research: corrective grammar and independent evaluation

## Sources
- https://www.elliottwave.com/waveopedia/combinations/
- https://www.elliottwave.com/waveopedia/triangles/
- https://doi.org/10.21314/jcf.2016.322 (Bailey et al., 2017)
- https://pureelliottwave.com/wp-content/uploads/2026/03/Pure_Elliott_Wave_Rules_and_Guidelines.pdf (practitioner interpretation, not empirical validation)

## Code audit
badang_analysis_v13.py blob 0797228cdfe89a2d83c77cd5ec0b94e837f51d2e: wave_candidates uses last four/six pivots; no WXY grammar in this function. ABC B/A upper bound .886 excludes flats. The replay module blob 7db914d8eff96f155f48a3345d693ec47ae29847 records prefixes, not outcomes. Caller must supply closed candles; prefix slicing alone does not prove input integrity.

## Proposed research grammar
Separate directional multiple zigzags from sideways combinations; W and Y must themselves be candidate corrections, X a connecting correction. A triangle may be the final component, not an arbitrary intermediate component. A contracting triangle requires alternating A–E and converging boundaries; E trendline overshoot alone is not invalidation. Internal subdivisions and parent position must be verified separately. Treat triple threes as disputed/rare; do not force them. Volume/ATR contraction is supporting evidence, not a hard rule. Preserve competing impulse/diagonal/triangle/combination hypotheses, and never infer a reversal solely from a rejected hypothesis.

## Evaluation protocol (proposed, not executed)
Freeze candidate definitions and parameters before an untouched chronological BTC/ETH Bitget 1H/4H/1D sample. Verify timestamps and closure, and use only lower-timeframe bars closed by the parent decision time. Deduplicate repeated observations by scenario identity (symbol, timeframe, pattern, pivot timestamps). Evaluate forward 4/12/24-bar outcomes separately; purge overlapping outcome windows at split boundaries. Use next-bar open as hypothetical entry, explicit fee/slippage and historical funding, pessimistic ordering if stop and target hit in same OHLC bar. Compare baseline, wave grammar, and incremental RSI/MACD/ADX/ATR/VWAP/OI/CVD ablations on identical samples. Missing OI/CVD is unknown, not zero. Regimes defined from past data only. Report coverage, abstentions, adverse/favorable excursion, net return, drawdown, sample size and uncertainty. Record all attempted configurations; PBO/CSCV is supplementary, not a replacement for chronological untouched evaluation. No actual data or profitability claim in this audit.

## Limits
No original Elliott full-text review or independently labeled historical chart in this run. No runtime engine changes, orders or deployment.