# 5.50 read-only evidence — 2027-01-01 19:10 KST

GitHub Actions run 53123723668, job 164504585664, artifact 18394812974;
source commit faf82c4a459c77468c3dcea4421e446dc7fd36d8.
ZIP SHA256 80af7f9cc056cd1a76966382db2f92b68b925998f2e462fe46c3d2ce060456e6.
21 targeted tests passed. No order, score or UI changes.

5.48 fixed score cohort: 20/20 complete, no failures. Original normalized freeze SHA256
7bf817701694e35fdf4c595840640a71440b2d966a600a7a8e162bc4956a71fa unchanged.
Paired same cases (technical vs last-four-bar direction):
- Scalp: 2/10 vs 4/10; illustrative 0.22% cost-adjusted positive 1/10 each.
  Technical-score 90+ 0/2 direction matches; not integrated-score 90+.
- Swing: 4/5 vs 3/5; five unavailable technical directions excluded explicitly.
  All five experienced adverse excursion >=0.5%; 2/5 positive after model cost 0.22%.
  No integrated 90+ examples. Each mode has one time window only.

5.50 fixed retrospective swing: 60/60 records, 30 verified symbol/frame sources,
zero reported missing or source errors; six time clusters, not 60 independent dates.
Every source frame used 260 exact historical closes. Summary and grouping recalculated
locally against downloaded artifact; raw historic pages not included, only provenance
hashes and derived records; re-collection needed for independent candle verification.
The directional counts below exclude flat outcomes from denominators:

| 1H EMA20/50 orientation subgroup | 4h | 12h | 24h |
|---|---:|---:|---:|
| All | 31/60 | 31/60 | 28/59 |
| 1D same | 16/24 | 12/24 | 14/24 |
| 1D opposite | 15/36 | 19/36 | 14/35 |
| 4H same | 22/44 | 23/44 | 15/43 |
| 4H opposite | 9/16 | 8/16 | 13/16 |
| Both 4H+1D same | 10/14 | 8/14 | 6/14 |
| Both opposite | 3/6 | 4/6 | 5/6 |
| Mixed/neutral | 18/40 | 19/40 | 17/39 |

Joint-aligned coverage 14/60 (23.3%), median adverse excursion 0.56%, 1.02%, 1.93% over 4/12/24h.
The raw joint-aligned 12h 8/14 becomes only 35.6% when equally weighting eligible time clusters.
4H opposition group had 12 DOWN and 4 UP observations; regime and direction confounding remain.
No directional score increase or trading gate change is warranted. Opposed-group results cannot justify a reversal signal.
Prospective, non-overlapping day cohorts balanced by direction and expanded confirmation/level/volume evidence are next.

Exact artifact SHA256:
- score_prospective_548_follow_final.json: 19289c65b5fd85e96f17b68c8473be8cd36d5fc7c88923441e65c5655c60e4e3
- score_path_risk_549_final.json: f50b92bbf808d270a72d5daec837388d87f5527802b188a620fda1326678f46b
- swing_alignment_550.json: c292769070215ab7cf9f1e2c1d6997070a2b73e4612b1224bc075699406ba8ea
