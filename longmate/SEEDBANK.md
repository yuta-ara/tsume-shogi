# Low-score short reference bank

The source pool is distinct from accepted puzzles. Freeze the ranked reference snapshot (11–49 plies, Astra score <=50), and archive the pinned ShogiBoardQ 15–49-ply records with their license and origin. External records are initially unscored; only externally scored records <=50 are mined. Production selection remains 75+ and the existing initial promotion filter. All new candidates use the existing Shidare verification.

`ranked.json.gz` / `external.json.gz`: immutable source rows, SFEN, USI moves, origin, source rating if available. `calibration.json`: frozen Astra configuration and calibration for external source scores. `external-scores.json.gz` and `progress.json`: rating and mining cursors. `manifest.json`: checksums, source revision, and policy. No third-party modern puzzle site content is committed. Reuse the pinned source files and preserve upstream attribution and license.

Mining enumerates alternatives in the tail, bounds the search and extracts proven shortest lines. It is a sampling approach, not exhaustive enumeration of all branches. No changes to the acceptance proof or production ranking weights.