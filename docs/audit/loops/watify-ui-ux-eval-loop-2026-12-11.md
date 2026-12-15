# Watify — Frontend UI/UX: Eval Loop Baseline (no fixes yet)

| | |
|---|---|
| **Date** | 2026-12-11 |
| **Scope** | Every page of the Next.js frontend: login, dashboard, connect, groups, send, history, profile |
| **Result** | **44% — "not ready"** (below 50). 13 of 33 checks pass. **4 Must-have failures**. |
| **Replaces** | The 8-check UX aspect in `watify-fit-eval-loop-2026-12-11.md` (27%, later 67%). That sample was too thin; this one covers 33 checks, including flows that sample never looked at. The fixes already made (time display, phone message, "sent" wording) are counted here as passes. |
| **Code** | Current branch `auth_eval_loop` at `2c10b30`. Nothing was changed. |
| **How it was measured** | A real Chrome session on a **throwaway copy** of the app (own database, own ports, a test account created for this run, three fake contacts). Your live Watify was not touched and nothing was sent to a real number. |

---

## 1. Method

33 checks, written before measuring, each with a weight: **Must 3, Should 2, Could 1**. Pass counts 1, partial 0.5, fail 0. Bands as in the other reports (90+ ready, 75–89 near, 50–74 needs work, below 50 not ready); a failed Must caps the band at "needs work". At 44% the score is already below 50, so the band is **not ready** (the cap rule would only have limited it to "needs work").

What was done in the browser: logged in, ran an automated accessibility pass on each page, sent real form submissions (a normal and a same-instant double submit), opened the failed-job details, toggled the theme, stepped through focus, and loaded each page in a 390-pixel-wide frame to measure phone layout. Checks marked "read from the code" were not clicked, to avoid triggering destructive actions or browser pop-ups that would freeze the browser tool.

## 2. Scores

| Page | Pass | Score |
|---|---|---|
| Send | 3 / 8 | 37% |
| History | 4 / 8 | 56% |
| Groups | 2 / 6 | 36% |
| Connect | 1 / 1 | 100% |
| All pages (shared) | 3 / 9 | 41% |
| Dashboard | 0 / 1 | 0% |
| **Total** | **13 / 33** | **44%** |

## 3. Must-have failures (these matter most)

| ID | What was found |
|---|---|
| `UX-S4` **No confirmation before sending.** | Clicking Send Now sends immediately. A mis-picked group or a typo goes to everyone, and WhatsApp messages cannot be recalled. A good confirmation reads "Send to 38 people in Bootcamp Jan, now / at 7:00 PM IST?" |
| `UX-S5` **Scheduling shows no time zone.** | The time box is a bare date and time. Nothing on the page says which zone it means. The API now requires a zone, and the page silently uses the browser's. A person travelling or on a different-zone computer can schedule a webinar reminder hours off. |
| `UX-G3` **Delete group deletes immediately.** | One click removes the group and all its contacts. There is no confirmation and no undo. (From the code; not clicked.) |
| `UX-X4` **Unusable on a phone.** | All six pages scroll sideways: 653 px of content in a 375–390 px frame. The top bar never collapses into a menu. Marketing people often work from a phone. |

## 4. Other failures

**Send**
- `UX-S3` A same-instant double submit created **two jobs**, so everyone would be messaged twice. A real mouse double click created only one (`UX-S2` passes), so a person is protected. A script, or a bot that retries, is not. This is the API-level duplicate-send problem (`SE-02`), surfaced here.
- `UX-S6` Group dropdown and message box are not tied to their captions, and the date-time box has no label at all. Screen readers announce them as unnamed, and clicking the caption does not focus the field.
- `UX-S7` The form is fully usable while WhatsApp shows "Pairing…". You find out only when the job fails.

**History**
- `UX-H3` Failure reasons are raw codes: `send_timeout: no answer from WhatsApp in 30s (it may still be delivered)`, `wa_not_ready:disconnected`.
- `UX-H4` A scheduled job shows **0 / 0**, so you cannot see how many people it will reach.
- `UX-H5` No way to resend to only the failed recipients.
- `UX-H8` Cancel is one click (from the code).

**Groups**
- `UX-G4` Remove-contact is one click with no undo (from the code).
- `UX-G5` The Create button extends 38 px past its panel.
- `UX-G6` Two of three inputs have no programmatic label.

**All pages**
- `UX-X1` Every page's browser-tab title is just "Watify", so several open tabs cannot be told apart.
- `UX-X3` The current page is not marked in the navigation, visually or for assistive technology.
- `UX-X5` Seven to fifteen controls per page are under 32 px high at phone width (hard to tap).
- `UX-X8` No skip-to-content link.
- `UX-X10` The dashboard still describes "WhatsApp notifications for your friend watchlists" and "friend groups". That is not how you use it (bootcamp, meetup and webinar promotions).

## 5. What already works

- The Send page states the recipient count and has a character counter (`UX-S1`, `UX-S8`).
- A real double click is safe (`UX-S2`).
- History shows each recipient's status and error, refreshes every 3 seconds, and explains `missed` (`UX-H2`, `UX-H6`, `UX-H7`).
- The scheduled time is right for the viewer's zone, bad phone numbers and duplicates give clear messages (`UX-H1`, `UX-G1`, `UX-G2`).
- The Connect page is clear and updates itself (`UX-C1`).
- Language, one heading and a main landmark on every page; visible focus rings (focus was emulated, not a real keyboard walk); a labelled working theme toggle (`UX-X2`, `UX-X7`, `UX-X9`).
- Dark theme contrast: no failures among about 58 text elements.

## 6. Proposed fix order

1. **Send page confirmation** with count, group and time with zone (`UX-S4`, and with it `UX-S5`'s display).
2. **Time zone shown next to the schedule box**, and the zone name included in the confirmation (`UX-S5`).
3. **Confirm Delete group**; confirm or undo for remove-contact and cancel (`UX-G3`, `UX-G4`, `UX-H8`).
4. **Phone layout**: a collapsing menu for the top bar and a check that each page fits 390 px (`UX-X4`, `UX-X5`).
5. **Quick wins**: labels (`UX-S6`, `UX-G6`), page titles (`UX-X1`), current-page marker (`UX-X3`), Create button overflow (`UX-G5`), human-readable failure reasons (`UX-H3`), recipient count on scheduled jobs (`UX-H4`), dashboard wording (`UX-X10`), skip link (`UX-X8`).
6. **A WhatsApp-not-ready banner on Send** (`UX-S7`) and a **resend-failed action** (`UX-H5`): these need small API additions.
7. Duplicate-submit protection at the API (`UX-S3`) goes with the separate duplicate-send fix.

Fixing items 1–5 should lift the score into the 80s and clear all four Must failures.

## 7. Not measured

- **Real keyboard walk** (Tab order, traps). Focus rings were checked by emulating focus.
- **Light-theme contrast** beyond a visual check of the buttons; **screen reader** behaviour beyond label and landmark checks.
- **Login, register, profile** flows (loaded and scanned only; no password-change or logout flow was exercised).
- **Slow or failing network** (error and loading states), and very long names or messages.
- **Other browsers**, and a real phone (the frame test measures layout, not touch behaviour).
- The Cancel and Delete behaviours were read from the code, not clicked.

## 8. Files

`evals/ux/ui_ux_baseline.json` (all 33 checks with evidence). The checks are measured by hand in a browser plus an in-page accessibility script; there is no automated runner yet. A permanent browser test (Playwright is already configured in `frontend/e2e`) would be the follow-up.
