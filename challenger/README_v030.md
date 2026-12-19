# v0.30 — read-only QMI dashboard integration

Recovered v0.29; baseline 98 tests passed. Added QMI_LEDGER_PATH environment configuration to web_service.py. Set it to an existing MarketLedger SQLite file on a persistent volume; the web process opens it read-only and displays aggregate contract counts, observation count and latest asserted quote timestamp. Missing or invalid databases fail closed. No raw contracts or credentials exposed. Timestamp is not authenticated and does not imply a live feed. Existing forecasting and prospective ledger remain unchanged.

Run `python -m pytest -q` (100 passed). Run `QMI_LEDGER_PATH=/absolute/path/to/market.sqlite python web_service.py` and inspect `/api/status`. Hosted persistence and public deployment are not verified; free ephemeral hosting alone does not provide durable storage. No fresh observations collected. Rollback: original v0.29 archive.
