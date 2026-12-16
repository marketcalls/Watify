# Watify audit reports

New here? Read [How an eval loop works](EVAL_LOOP.md) first (scoring, steps, what a report contains, how to add a feature). Then start with the summary and open the loop for the area you care about. The scripts and raw results behind each loop are in `evals/<area>/` (see `evals/README.md`).

- [Validation summary, all loops in one view](watify-validation-summary-2026-12-14.md)

## loops/ : one report per eval loop

Each has the baseline score, the fixes, the re-run, a per-check diff and the regression.

| Report |
|---|
| [Watify — Auth Area: Eval Loop Run](loops/watify-auth-eval-loop-2026-12-10.md) |
| [Watify compliance eval loop: STOP replies, consent, alert outside the app](loops/watify-compliance-eval-loop-2026-12-15.md) |
| [Watify eval loops: API contract, send guard and the remaining gaps](loops/watify-api-contract-and-send-guard-loop-2026-12-15.md) |
| [Watify — Delivery Status and Failure Isolation: Eval Loop Run](loops/watify-delivery-failure-eval-loop-2026-12-11.md) |
| [Watify engineering eval loop: what else can be improved (2026-12-14)](loops/watify-engineering-eval-loop-2026-12-14.md) |
| [Watify — Eval-Loop Validation Report](loops/watify-eval-loop-validation-2026-12-10.md) |
| [Watify — Eval Loop by Aspect (fit for Watify)](loops/watify-fit-eval-loop-2026-12-11.md) |
| [Watify eval loop: hardening (dependencies, headers, cookies, errors)](loops/watify-hardening-eval-loop-2026-12-14.md) |
| [Watify eval loop: send history survives group and contact changes](loops/watify-history-retention-eval-loop-2026-12-11.md) |
| [Watify performance: eval loop, 2026-12-14](loops/watify-performance-eval-loop-2026-12-14.md) |
| [Watify privacy at rest: eval loop, 2026-12-14](loops/watify-privacy-at-rest-eval-loop-2026-12-14.md) |
| [Watify production readiness: eval loop, 2026-12-14](loops/watify-production-readiness-eval-loop-2026-12-14.md) |
| [Watify — Requirements-Based Eval Loop](loops/watify-requirements-eval-loop-2026-12-10.md) |
| [Watify — Restart Safety: Eval Loop Run](loops/watify-restart-safety-eval-loop-2026-12-11.md) |
| [Watify robustness: eval loop, 2026-12-14](loops/watify-robustness-eval-loop-2026-12-14.md) |
| [Watify security leftovers: eval loop, 2026-12-14](loops/watify-security-leftovers-eval-loop-2026-12-14.md) |
| [Watify eval loop: truthful status and resend to failed recipients](loops/watify-status-resend-eval-loop-2026-12-14.md) |
| [Watify — Time Zones and Phone Numbers: Eval Loop Run](loops/watify-timezone-phone-eval-loop-2026-12-11.md) |
| [Watify — Frontend UI/UX: Eval Loop Baseline (no fixes yet)](loops/watify-ui-ux-eval-loop-2026-12-11.md) |
| [Watify UX, accessibility and mobile: eval loop, 2026-12-14](loops/watify-ux-a11y-mobile-eval-loop-2026-12-14.md) |
| [Watify eval loop: WhatsApp connection health](loops/watify-wa-health-eval-loop-2026-12-11.md) |

## design/ : build and fix notes (not eval reports)

- [Watify agent API, phase 2: sending with owner approval](design/watify-agent-api-phase2-2026-12-11.md)
- [Watify agent API, phase 3: docs, agent instructions, drift check](design/watify-agent-api-phase3-2026-12-11.md)
- [Watify — Frontend UI/UX: Fix Pass Results](design/watify-ui-ux-fix-pass-2026-12-11.md)
