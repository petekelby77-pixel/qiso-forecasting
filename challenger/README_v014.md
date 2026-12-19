# v0.14 — scoreboard snapshot provenance
Parent: v0.13, preserved separately. Frozen model manifest unchanged.
Run `python -m pytest -q` (71 passed in this run).
Capture in a network-enabled environment: `python -m challenger.snapshot nba 2026-11-27 snapshots`.
The capture stores normalized raw JSON, retrieval time, URL and payload SHA-256; load verifies payload integrity and returns normalized scoreboard and original observation time. Local timestamps and metadata are not independently authenticated. Do not use injected test fetchers for production evidence. No automatic settlement is triggered by capture.
Actual NBA endpoint attempt failed with temporary DNS resolution error. No fresh games or prospective predictions recorded. Ledger CLI verified frozen manifest and returned {}. Original model and data unchanged. Roll back by extracting v0.13 into a separate directory.
