# BADANG 5.60 support/resistance integrity — 2027-01-02 KST
## Scope and actual evidence
Code commit 6654a1093fb1ef764d20d2675fabcd447bda79c9. Actions 53237070605; offline 48 tests passed, live BTC scalp and swing both pages passed; historical job 164863466216 passed, including exact source-based independent execution of the same code (byte-identical summary and result gzip). Artifact 18440628498 ZIP SHA256 3c91e23d409db46f6c8798a116c543bc804d3d7dcf32a996691d4beac676140e. Source gzip SHA256 cda383189ffb6117e647974ca92a17fecd3cc117c2f2c52d4e89ed6fb0ac795c, results gzip 238e866878e1c12969cad22c45e073c24cef93d7bbf70079243b45fd249aa6c3, summary 7b10baf0dcb97a661ebddc2e7e9f9edf19129b9b15aecdbc40dfd32c35e0784d. 120/120 actual source groups, 700/700 snapshot windows (600 scalp, 100 swing), no missing fetch/window; 4,706 zone observations (3,515 scalp, 1,191 swing incl nearby; not unique independent events). 60 scalp and 10 swing time clusters. Two completed historical periods, not prospective. Exact baseline 5.38 rank replay on identical fixed zone with verified current input. No score or gate change.
## Chronology repair
All 196 grade changes were downgrades; 145 former STRONG downgraded (135 scalp primary, 10 swing primary/nearby). Of the 145, 45 had a first post-buffer contact and full follow (all scalp): 38 close-break, 6 sustained >=0.5 ATR rebound, 1 inside; 17 contacted before observation window and 83 untouched. These are retrospective correlated observations, not transaction hit rate or a calibrated probability. Swings in downgraded subset had no evaluable post-buffer contact; do not assert swing accuracy improvement. Evidence repair prevents counting ambiguous higher-frame candles containing a lower-frame break as fresh reaction.
## Corrected main ladder: strong grade first-contact outcomes
| Mode / side | Close break | Rebound held | Weak hold | Inside end | Untouched | Before window |
|---|---:|---:|---:|---:|---:|---:|
| Scalp support | 110 | 34 | 2 | 9 | 273 | 51 |
| Scalp resistance | 90 | 37 | 0 | 2 | 309 | 52 |
| Swing support | 6 | 7 | 0 | 0 | 43 | 0 |
| Swing resistance | 3 | 2 | 0 | 0 | 60 | 8 |
Remaining STRONG is structural evidence only. Several stronger grade groups still break frequently; no signal thresholds promoted. Near/primary may overlap; 30 scalp within-ladder overlapping band observations flagged. Follow-up: predeclared prospective independent grade calibration conditional on ATR distance, separate support/resistance and timeframe, time-cluster uncertainty; distinguish repeated/first touch and width. Preserve 5.58 independently preregistered swing score cohort. 
## Deployment
Render test service only: dep-dcs67enlot8c73918qbg, live 2027-01-02 11:41:34 KST, deployed code SHA 6654a109. Existing score engine pins unchanged. No main or operational server changes.
