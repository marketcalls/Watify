# Watify eval loops: API contract, send guard and the remaining gaps (2026-12-15)

Companion to the compliance loop of the same day. Method as before: weighted checks (Must 3, Should 2, Could 1; PASS 1, PARTIAL .5, FAIL 0), baseline on the committed code (`git archive`), fix, re-run, per-check diff, then the full regression. Everything ran on throwaway servers; the live app on 3000 and 8000 was not touched and nothing was sent to WhatsApp.

## Results

| Loop | Before | After | Eval |
| --- | --- | --- | --- |
| Compliance (STOP replies, consent, alerts and events) | 9/28, 35% | 28/28, 100% | `evals/compliance` |
| API contract (error envelope, OpenAPI) | 3/12, 19% | 12/12, 100% | `evals/api_contract` |
| Send guard (double click on Send) | 6/9, 56% | 9/9, 100% | `evals/send_guard` |
| Engineering (with 17 lessons guards) | 34/39, 91% | 40/42, 96% | `evals/engineering` |
| Fit scorecard (API quality) | 27% | 100% | `evals/fit/scorecard.py` |

Fit scorecard after this day: data integrity 100, API quality 100, sending 100, performance 100, user experience 100, messaging compliance 100. The two engineering checks still failing are CI-only (EN-01 audit suites in CI, EN-07 installer run in CI), which were left out on purpose.

## What changed

**API contract.** One handler for `HTTPException` and `RequestValidationError`: every error is `{error, detail, request_id}`, a refused value adds `fields: [{field, message}]`, and codes are snake_case (`not_found`, `method_not_allowed`, `validation_error`). The OpenAPI document declares 401/403/404/409/422/429/503 on every operation with one shared `ApiError` schema, and any valid key can read `GET /api/openapi.json` (it holds no data), so a bot can generate its client without a browser login.

**Send guard (SE-02).** An identical send from the website (same group, message and time) inside 20 seconds returns the first job (`200`, `Idempotent-Replay: true`). A cancelled job does not count. `WATIFY_DUPLICATE_SEND_WINDOW_S` changes the window, `0` turns it off. Keys keep using their `Idempotency-Key`.

**Events outside the app.** The alert address now also hears when a key's send is held for approval and when a send ends (counts only, no numbers, no message text).

**Performance (PF-03).** The groups list ran two queries per group; it now runs one grouped query. 200 mixed requests on 10 threads: p95 167 ms (was 1.75 s in the fit report), no errors.

**Tests.** `backend/tests/` holds 39 pytest tests (STOP classification and handling, error envelope, consent, double send, phone and time helpers, alerts, newer-database refusal); CI now runs `uv run pytest`, and installs use `uv sync --no-dev`. Browser flows: 7 Playwright tests (`evals/e2e`), run in the installed Chrome against a throwaway stack.

**File size.** `jobs.py` (835) and `whatsapp.py` (941) are under 800 lines: response shapes moved to `job_views.py`; the wars import shim, saved settings and types moved to `wa_wars.py`, `wa_prefs.py` and `wa_types.py`, with the old names still importable.

**Dependencies.** `pip-audit` on the production requirements: no known vulnerabilities.

## Found on the way

- Performance eval failed with `NOT NULL constraint failed: contact.consent_source`: the new column had no database default for raw inserts. Fixed with a server default and guarded by a check.
- The first version of the group-count change deleted two helpers by mistake; the fit eval's 422s showed it within minutes, and a `ruff` run now follows every such edit.
- `evals/fit/run_fit_eval.sh` was written for the old folder layout and hung; rewritten.
- Next.js refuses a second dev server in the same folder, so the e2e stack uses its own `distDir` (`NEXT_DIST_DIR`).

## Not done

- EN-07: the installer needs systemd, nginx and a real domain; Docker Desktop's engine is not running here, so it was not executed. EN-01/EN-07 need CI changes.
- `evals/ux` browser suite not re-run on the final frontend; the consent column and notice have not been checked visually at 360/768/1280.
- Throughput beyond PF-03 (a load test at higher concurrency) was not measured.
