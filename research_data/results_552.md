# BADANG 5.52 — fixed swing pullback study, 2027-01-01 KST
Research only; no score, UI, order or infrastructure changes. Frozen 5.51 prospective observations remain unchanged; no future outcome of 5.51 queried.

## Provenance
- Code commit 761143483c9ef86ef152eef14a5a6df3315c3da9; workflow 53125611195, job 164510464605, all 26 targeted tests passed.
- Actual historical Bitget: 180/180 observations; 90 symbol/frame/period sources; missing 0, 18 UTC time clusters. Entire retained normalized source archive 29,910 bars (overlap between symbols/timeframes/periods is not independent data). Three fixed periods November 3–10, November 20–27, December 1–8 UTC; separate from 5.46 and 5.50 dates, not independent of all prior project research.
- Artifact 18396510373 ZIP SHA256 024e55afef050015f3038d15e90737698aecbeba01e42a724850319e62261196. All five source/result file hashes verified. Offline verify recomputed all 180 records from exact raw normalized sources. Integer times, hashes, labels and counts exact; finite float comparison tolerance 1e-12 only to accommodate Python 3.11/3.12 last-ULP differences, no categorical differences. Protocol SHA256 7808a7cd0badda854e7f17cb90e2cea73e35f4fd4edf30e11c863a867d97a2b1, records SHA256 d691038c914c92a32105efa86e5c5ab2ac611e30d8e26ed68561b2f12d6e998c.

## Identical-case direction agreement (not trade returns)
1H pullback was directional in 92/180 observations, across 14 of 18 daily time clusters. Compare on precisely those same nonflat cases. 4H had 66 and 1D 63 comparable cases.

| Horizon | EMA on 92 1H cases | 1H pullback hypothesis | Difference pp | Equal-day difference pp |
|---|---:|---:|---:|---:|
| 4h | 63/92 | 49/92 | -15.22 | -4.31 |
| 12h | 41/92 | 57/92 | +17.39 | +20.69 |
| 24h | 22/92 | 52/92 | +32.61 | +30.69 |

1H 12h lift by period: A +11.76pp (18 vs 14/34), B +9.52pp (26 vs 22/42), C +50pp (13 vs 5/16); 24h +23.53/+33.33/+50pp respectively. 4H pullback differences -18.18/-12.12/-6.06pp, 1D -17.46/-7.94/+1.59pp over 4/12/24h. For 1H 12h median adverse excursion EMA 1.47%, pullback 1.34%; pullback 61/92 reached >=1% adverse excursion. 24h corresponding medians 3.37% vs 2.20%, pullback 74/92 reached >=1%. Do not construe as risk-adjusted or executable trade performance.

## Post-hoc sensitivity: competing simple explanations
The 24h wave improvement over a weak EMA baseline is not proof of useful wave prediction. Compare with simple competing descriptive baselines on those precise 92 cases (not pre-registered for inference; no tuning):

| Horizon | Pullback | Opposite EMA | Prior 4 closed hours open-to-close direction | Opposite prior4 |
|---|---:|---:|---:|---:|
| 4h | 49 | 29 | 47 | 45 |
| 12h | 57 | 51 | 43 | 49 |
| 24h | 52 | 70 | 56 | 36 |

12h appears worth a prospective check; even one-day exclusion leaves the pullback-minus-EMA difference +9.52..+25.61pp and pullback-minus-opposite-EMA +1.18..+18.29pp; one-symbol exclusion +13.58..+21.25pp and +1.22..+9.52pp, respectively. All are descriptive, correlated and small, especially against simple contrarian comparator; 24h pullback is worse than opposite EMA by -19.57pp and prior4 direction by -4.35pp. Do not switch to an inverse EMA or raise a score from this observation. Need fresh nonoverlapping prospective cohorts, data available before entry, market regime/direction diversity and explicit execution/cost assumptions before trading-rule conclusions.

## Exact artifact SHA256
- swing_pullback_552_results.json.gz 99ec3535e3e442033991858c92689e8230ce2dbd04ec06852c374cccd16d3ebb
- swing_pullback_552_sources_A.json.gz ec9276c43ec8a507e1ef1faedd4e22e0e4583a073c1d7e8d15c7f956fb475a44
- swing_pullback_552_sources_B.json.gz a2c8f657c6e1bd74bf4f9f02c7c159c4ccdfc7d9dfc304262849197b0be0a991
- swing_pullback_552_sources_C.json.gz adeff2b7b058ded0b241bd788b1d2141a45b9a682b394bd5e413c8589df2314d
- swing_pullback_552_summary.json 376bcf8a371cdc532fd32295c1ff91bbcbd16f7e5dcd9900c84c053199a2401c

Preserve posthoc output separately. Next: follow 5.51 only after its due times; then pre-register a different multi-day swing pullback test with 12h primary hypothesis plus all horizons and simple comparators, no score tuning.
