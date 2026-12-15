# Watify — Frontend UI/UX: Fix Pass Results

| | |
|---|---|
| **Date** | 2026-12-11 |
| **Result** | UI/UX eval **44% → 95%** (13 → 30 of 33 checks). **All 4 Must-have failures cleared.** |
| **Baseline** | `watify-ui-ux-eval-loop-2026-12-11.md` (same 33 checks, same method) |
| **Code** | Branch `auth_eval_loop` on top of `ac672a2`, **uncommitted**. |
| **How it was measured** | The same real-Chrome pass as the baseline, on a fresh throwaway copy of the fixed app (own database and ports, a generated test account, the same seed data). Your live Watify was not used for testing and nothing was sent to a real number. |

---

## 1. Scores

| Page | Before | After |
|---|---|---|
| Send | 37% | **100%** |
| History | 56% | **89%** |
| Groups | 36% | **100%** |
| Connect | 100% | 100% |
| All pages (shared) | 41% | **91%** |
| Dashboard | 0% | **100%** |
| **Total** | **44% (not ready)** | **95% (production-ready band)** |

Passing: 30 of 33. Partial: 2 (`UX-X5` tap size, `UX-X6` light-theme contrast). Failing: 1 (`UX-H5`, resend only the failed).

## 2. The four Must failures

| ID | Before | After |
|---|---|---|
| `UX-S4` send confirmation | Sent on one click | A dialog states **who** ("3 people in Bootcamp Jan"), **when** ("Right away", or the exact time with zone), the message text, and "WhatsApp messages cannot be recalled". Focus starts on the safe "Go back" button; Escape cancels and sends nothing. |
| `UX-S5` time zone on schedule | Bare time box | "Time zone: Asia/Calcutta (UTC+05:30) (this computer's zone) — sends Fri, Dec 11, 2026, 12:53 PM GMT+5:30", repeated in the confirmation. A time in the past is refused on the page. |
| `UX-G3` Delete group | Deleted on one click | "Delete the group 'Bootcamp Jan'? This removes the group and its 3 contacts. It cannot be undone." |
| `UX-X4` phone width | All 6 pages scrolled sideways (653 px in 375) | All 6 fit (375 in 375). The top bar becomes a **Menu** button; tables scroll inside their own box. |

## 3. Everything that changed

**Send page**: confirmation dialog; zone shown and echoed; every control labelled (Group, Message, Date and time, Min, Max); warning banner when WhatsApp is not connected, with a link to Connect; a synchronous guard so instant repeat clicks make one job (three instant clicks on Confirm made 1 job).
**History**: failure reasons in plain words ("This number is not on WhatsApp.", "WhatsApp did not answer in time. The message may still arrive, so check before sending it again."), raw code kept as a hover tooltip; scheduled jobs show **0 / 3** (expected recipients) instead of 0 / 0; cancel asks first.
**Groups**: Delete group and remove-contact ask first; Create button no longer overflows; Name, Phone and New group inputs labelled; wording is "contact groups".
**All pages**: a distinct title per page ("Send message · Watify"); the current page is marked (highlight and `aria-current`); a skip-to-content link; the phone menu; larger tap targets on phones; dashboard and home wording describes announcements to contact groups instead of "friend watchlists".

Code: new `ConfirmDialog` (accessible, Escape, focus handling, portal), `lib/timeZone.ts`, `lib/friendlyError.ts`, a layout file per route for titles, and one backend change (`routers/jobs.py`: a pending or scheduled job reports its group size as its count until attempts exist).

## 4. A bug I introduced and fixed in the same pass

The first version of the History cancel dialog was rendered inside the table body, which is invalid HTML and logged a hydration error. The browser console check caught it. Dialogs now render in a portal on the page body; the cancel dialog is no longer inside the table and the console shows no errors.

## 5. Regression

| Suite | Result |
|---|---|
| 83-check probe | **73**, no check changed state |
| 32 requirement checks | unchanged (10 / 6 partial / 16) |
| Auth eval | **23 / 23** |
| Time zone and phone eval | **37 / 37** |
| Sending eval | **18 / 18** |
| Frontend unit tests (3 new for the helpers) | **12 / 12** |
| `tsc --noEmit` | 0 errors |

A new runner for the probes is in `evals/requirements/run_probes.sh`.

## 6. Still open

- **`UX-H5` resend only the failed recipients.** Needs a small API addition (create a job from a previous job's failed list). Not done.
- **`UX-X5` tap size.** 2 controls per page are still under 32 px high on a phone (was 7 to 15).
- **`UX-X6` light-theme contrast.** Spot-checked by eye only.
- The API still accepts two identical jobs if called twice (`SE-02`). The page now prevents it, a bot calling the API does not.

## 7. Not measured

- Confirming the destructive actions end to end (the Delete, Remove and Cancel dialogs were opened and cancelled; I did not confirm them in this pass).
- A real Tab-key walk through the dialogs, and screen readers.
- Login, register and profile pages beyond their titles; light-theme look of the new dialogs; a real phone.
- The skip link was found in the page, but not seen appearing on a real Tab press.

## 8. Files

`evals/ux/ui_ux_after1.json` (the 33 checks after the fixes; the baseline stays in `ui_ux_baseline.json`) and `run_probes.sh`.
