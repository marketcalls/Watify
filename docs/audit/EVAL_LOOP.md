# The eval loop: how Watify is measured and changed

An **eval loop** is how an area of Watify is improved with proof. You measure first, fix, measure again, and write down
what changed. Every report in `docs/audit/loops/` is one loop. This page explains the method so the next one is done the
same way, and tells you where everything lives.

## The idea in one paragraph

Pick one area (for example "STOP replies and consent"). Write checks that say what "good" means. Run them against the
**committed code** to get a **baseline**. Fix the code. Run the same checks again. Compare check by check. Then run
everything else to prove nothing else broke. The report holds the numbers, the fixes and what was left open.

## Scoring

Every check has a tier. A pass earns points by tier, so a broken Must matters more than a broken Could.

| Tier | Weight | Meaning |
|---|---|---|
| Must | 3 | the product is wrong or unsafe without it |
| Should | 2 | an ordinary user would hit the problem |
| Could | 1 | polish |

| Result | Points |
|---|---|
| PASS | 1 |
| PARTIAL | 0.5 |
| FAIL | 0 |

**Score** = points earned ÷ points possible, weighted. A suite also prints its **must-fails**; any failed Must stops a
release, whatever the percentage.

Bands used in the scorecards: 90 and over production-ready, 75 to 89 near, 50 to 74 needs work, under 50 not ready. A
failed Must caps the band at "needs work".

## The steps

1. **Write the checks first.** Put them in `evals/<area>/<area>_eval.py`. Each check has an id (`CX-01`), a tier, a
   plain sentence, and evidence it prints. Use a real browser, real HTTP and a real database where the bug could hide there.
2. **Baseline.** `bash evals/<area>/run_<area>_eval.sh old OUT.json` runs against the committed code (a `git archive` copy).
   Keep the result as `<area>_baseline.json`.
3. **Fix.** Small, one cause at a time. Each fix names the check it closes.
4. **Re-run.** `... new OUT.json` runs against the working tree. Keep it as `<area>_after.json`.
5. **Per-check diff.** A table of every check: before, after, and "fixed", "same" or "worse". Nothing may get worse.
6. **Regression.** Run the whole set (`evals/run_regression.sh`). A fix in one area often breaks another.
7. **Report.** Write `docs/audit/loops/watify-<area>-eval-loop-<date>.md` and add a row to `docs/audit/README.md`.
8. **Add the guard.** If the loop found a new kind of bug, add a `LS-` check to `evals/engineering/` so it cannot return.

## Rules every eval follows

- Throwaway servers only: a temporary folder, ports 187xx to 189xx, `127.0.0.1`, a fake WhatsApp layer. The live app on
  3000 and 8000 is never touched, and no real message is sent.
- `WATIFY_SESSION_ENCRYPTION_KEY` is blanked, so a real key in `backend/.env` cannot change a result.
- A check that measures a design which was changed **on purpose** is updated, and the change is written in the report.
  It is never left failing and never quietly deleted.
- The checks are written by the same people who write the code. A 100% score means the **known** problems are closed.
  It does not mean there are no others. Say so in the report.

## What a report contains

Use the same headings so reports can be compared:

1. **Result**: baseline and after, passes, weighted score, must-fails.
2. **Why this loop**: what was found in real use that earlier checks missed.
3. **What was checked**: the groups of checks, in a sentence each.
4. **Per-check diff and the fixes**: the table, then a numbered list of fixes with commit ids.
5. **Still open**: what was left, in order of value, with effort.
6. **Verified outside the scored checks**: build, audits, size, anything measured by hand.
7. **Validation of the eval itself**: how you know the checks are not fooling you.
8. **Regression**: the full list of suites and their results.
9. **Not validated**: what was never tested (real phones, a real server, other browsers).
10. **Decisions for the owner**: questions only the owner can answer.

## Where things are

| What | Where |
|---|---|
| Scripts, runners, baselines and results, one folder per area | `evals/<area>/` (index and "when to run what": `evals/README.md`) |
| Run everything, or only the quick checks | `evals/run_regression.sh` and `evals/run_regression.sh --fast` |
| The reports | `docs/audit/loops/` (index: `docs/audit/README.md`) |
| All loops in one view | `docs/audit/watify-validation-summary-2026-12-14.md` |
| The latest scorecard, with final numbers | section 0 of `docs/audit/loops/watify-engineering-eval-loop-2026-12-14.md` |
| Bugs that must not return | the `LS-` checks in `evals/engineering/engineering_eval.py` |
| What changed in each release | `CHANGELOG.md` |

## Adding a new feature (for example a bot or agent)

1. Start a new area folder, `evals/<feature>/`, and write its checks first.
2. Run it against the old code for the baseline.
3. Build the feature behind a switch that defaults to off.
4. Re-run, diff, then run the full regression.
5. Add the area to `evals/run_regression.sh` and `evals/README.md`, write the report, and add the report to `docs/audit/README.md`.
6. Add a changelog entry under `[Unreleased]`, then make the release (`scripts/bump_version.py`).

## What the evals do not cover yet

Real WhatsApp delivery to another phone, real incoming replies, a real alert receiver, the installer on a real Linux
host (EN-07), and the audit suites in CI (EN-01). Safari and Firefox were not tried.
