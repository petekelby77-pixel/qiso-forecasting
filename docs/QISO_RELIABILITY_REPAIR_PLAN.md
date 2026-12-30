# QISO Reliability Repairs — Evidence-First Plan

Base: `main` at the reviewed deployment commit (2026-12-30 audit).
Working branch: `qiso/reliability-repairs-2026-12`

## Guardrails

- Paper/research only. No real-money automation.
- Do not modify `main`, deploy to production, or change live Render settings from this work.
- Do not create a paid database, add paid data providers, or store credentials in Git.
- Preserve existing picks, ledger rows, screenshot originals, and archive provenance.
- Treat pending, void, and unverified records according to the existing scoring rules; never invent results.
- Each repair must have tests, a reproducible verification command, and before/after evidence.

## Workstream 1 — Durable paper ledger (first)

Current evidence:
- The repository includes `render.yaml` with a Render PostgreSQL database declaration and a `DATABASE_URL` mapping.
- The live Render service currently exposes only `QISO_LEDGER_PATH`; `DATABASE_URL` was not present in the live environment-variable names returned by the read-only audit.
- `challenger/ledger_db.py` supports PostgreSQL and SQLite.
- `migrate_ledger_to_postgres.py` copies the forecasts and settlements tables idempotently, but its existing parity check is based on row counts. Equal counts alone do not prove row-for-row equality.
- `web_service.py` invokes an automatic SQLite-to-PostgreSQL migration at startup when `DATABASE_URL` exists; the helper suppresses exceptions, so migration outcome needs explicit, safe observability.

Tasks:
1. Inspect the complete ledger schema, migration tests, startup behavior, and exact live SQLite source path.
2. Add deterministic row-level verification (stable keys plus normalized row hashes or exact row comparison), report source/target counts and mismatches, and test empty, partial, already-populated, and conflicting-target cases.
3. Ensure migration failure is visible in logs without exposing credentials or blocking health checks.
4. Test against a disposable local PostgreSQL instance or mocked/test database; do not connect to or alter production.
5. Document a separately approved cutover and rollback procedure. Do not perform cutover in this branch.

Acceptance:
- All source rows are represented exactly once in the target.
- Conflicting rows are detected rather than silently treated as parity.
- Re-running migration is safe and idempotent.
- Tests pass and restart/redeploy persistence is demonstrated in an isolated environment.

## Workstream 2 — Human Intuition 503

Current evidence:
- The `/api/intuition` and `/intuition` handlers catch exceptions and return 503 without logging the underlying exception.
- A later external check returned 200, so the reported failure is intermittent.

Tasks:
1. Add structured exception logging with traceback and route context, excluding secrets and user-sensitive payloads.
2. Exercise read, add, grade, import/export, and screenshot-status paths with regression tests.
3. Reproduce the actual failure before changing application behavior.

Acceptance:
- A failure produces a useful server-side traceback and a safe client response.
- Regression tests cover the reproduced cause.

Progress update (2026-12-30):
- Added server-side traceback logging to the Human Intuition GET, POST, PATCH, and DELETE exception handlers while retaining the existing safe 503 responses.
- Added a regression test that forces the API payload handler to raise and checks that the traceback reaches the test log. This test has been committed but has not yet been executed; no pass is claimed.
- Repository inventory did not find a `data/intuition_screenshots/` directory in the checked branch or the main `data/` listing. The seed JSON is present, but that is not the original image archive. This establishes that the originals are not currently available at that repository path; it does not establish that no other backup exists.
- The live endpoint's prior report of zero local images is consistent with the repository inventory. No screenshot originals have been recreated or overwritten.

## Workstream 3 — Screenshot preservation

Current evidence:
- The live intuition status reported no screenshot folder/files.
- The seed JSON contains transcribed records; this does not prove the original image files are present.
- Screenshot ingestion uses `QISO_INTUITION_SCREENSHOTS` or `data/intuition_screenshots`.

Tasks:
1. Inventory repository, available user-provided archives, and configured storage references without deleting or overwriting anything.
2. Distinguish original image files from transcribed seed records.
3. Add checksum-based inventory and a documented durable-storage integration design.
4. Do not fabricate or recreate missing originals.

Acceptance:
- Every recovered original has a checksum, stable identifier, and provenance.
- Missing originals are explicitly listed as unrecovered.

## Workstream 4 — Kalshi benchmark archive refresh

Current evidence:
- `qiso/kalshi_benchmark.py` reads `data/kalshi_benchmark_archive.json` as a static read-only archive.
- The inspected archive was generated 2026-12-26; no verified refresh builder was identified in the audit.

Tasks:
1. Trace all source files and provenance used to create the archive.
2. Identify an existing reproducible builder, if any; otherwise design one without changing archive output.
3. Add schema, timestamp, duplicate, settlement-state, and count validation.
4. Preserve tracked/shadow separation and existing historical rows.

Acceptance:
- Refresh is reproducible from documented inputs.
- Output includes generation time, source checksums, row counts, and validation results.
- No outcome is inferred or invented.

Progress update (2026-12-30):
- The archive reader is strictly read-only; repository search found no reproducible builder or refresh command for `data/kalshi_benchmark_archive.json`.
- The archive's declared source is `/workspace/predictions/kalshi_tracker_handoff_2026-12-26.json`, outside the repository. The related NB-46 test explicitly skips its source-data check when that handoff file is absent.
- `data/kalshi_gates_snapshot.json` preserves a Dec 26 snapshot and names the same external handoff as its source. It is not a replacement for the full archive input.
- The handoff was not found in the checked repository or the Library search results. Therefore no refresh has been generated. Rebuilding from the existing archive would only repackage old data and would falsely imply a fresh source refresh.

## Workstream 5 — Odds feed review

Current evidence:
- ESPN scoreboard feeds were responding in the audit.
- The optional Odds API integration was skipped because `THE_ODDS_API_KEY` was not configured in the live service.

Tasks:
1. Inventory current provider adapters and league coverage.
2. Compare free/low-cost options, rate limits, market coverage, timestamps, and licensing.
3. Keep provider credentials out of source control and logs.
4. Do not connect a provider or add paid usage without separate approval.

Acceptance:
- A documented provider comparison and cost/coverage recommendation exists.
- Existing ESPN behavior remains unchanged absent approval.

Progress update (2026-12-30):
- Existing odds path is ESPN scoreboard data, with an optional The Odds API adapter enabled only when `THE_ODDS_API_KEY` is configured. The adapter requests US-region h2h, spreads, and totals for NFL, NBA, CFB, CBB, NHL, and EPL; it writes raw payload envelopes with hashes and redacts the key in the stored URL.
- The Odds API's published free tier is limited to 25 requests/day, NBA + MLB, and moneylines; its Professional tier is listed at $29/month for 20,000 requests/month, 25 sports, and h2h/spreads/totals. That free tier does not meet QISO's six-league/full-main-market adapter scope.
- TheRundown advertises a $0 tier with five-minute-delayed pregame moneylines, spreads, and totals from DraftKings, FanDuel, and BetMGM, with 20,000 data points/day and 200,000/month. Its own pricing FAQ describes Free as for internal/personal use; public display rights therefore need separate confirmation or a paid license before use on the public QISO site.
- SportsDataIO publishes no fixed price for its production odds feed; pricing is scoped to leagues, data, and use case. Its free trial uses scrambled data and is unsuitable for real forecasts or public display.
- No provider has been connected, no key has been added, and no paid plan has been selected. ESPN remains the existing no-new-key baseline.

Progress update (2026-12-30):
- Added `.github/workflows/qiso-tests.yml` on the repair branch. It installs the repository requirements on Python 3.11 and runs `python -m pytest -q` for pushes to this branch and pull requests targeting `main`.
- Workflow is read-only with `contents: read`; it has no deployment, secrets, or production credentials.
- The workflow commit is `59b10e91aa85042d8bd76e5a2e8b22fb7a5f9a0c`. A run was not yet visible at the time of this check, so no test result is claimed.

## Execution order

1. Ledger verification and isolated persistence tests.
2. Human Intuition diagnostics and regression tests.
3. Screenshot inventory and preservation design.
4. Kalshi archive provenance and refresh validation.
5. Odds provider comparison.

## Release gate

No production deployment, live environment-variable changes, database provisioning, paid subscriptions, or merge to `main` is authorized by this plan. A separate explicit approval is required after review of the completed diff and test evidence.
