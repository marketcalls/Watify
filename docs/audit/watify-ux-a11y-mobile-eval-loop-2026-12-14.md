# Watify UX, accessibility and mobile: eval loop, 2026-12-14

Scope: every page (landing, sign in, register, dashboard, groups, send, history, connect, API keys, profile) at phone (360), tablet (768) and desktop (1280) width, in real Chrome, against a throwaway copy of the app. Plus the two gaps left by earlier loops: privacy controls on the website, and the exact "Sent to WhatsApp (24h)" tile.

## Method

27 checks, weights Must 3 / Should 2 / Could 1 (PASS 1, PARTIAL .5, FAIL 0), run against a `git archive HEAD` copy for the baseline and against the working tree for the result.

- **Environment** (`docs/audit/watify-eval/ux_env.py`): a seeded backend with the fake WhatsApp layer (ports 18991/18990, temp database, nothing real sent), a test account, three groups (one with 20 contacts including a 45-character name, emoji and a long group name), an empty group, and jobs in every state: all accepted, partly accepted (5 accepted, 2 failed, 1 unconfirmed, 1 skipped), all failed, one with an erased recipient, scheduled, awaiting approval, cancelled, missed, plus 242 more in the last 24 hours (so anything computed from the newest 200 jobs is visibly wrong: true 284 messages). The live app on 3000/8000 was not touched.
- **Browser suite** (`ux_suite.js`, `ux_audit.js`, axe-core 4.x): runs inside a same-origin frame of the chosen width (the browser window itself would not shrink below 1536 px) and measures overflow, target sizes, axe rules (WCAG 2.0/2.1/2.2 A and AA plus best practice) in dark and light theme, structure, titles, skip link, focus rings, dialog behaviour, live regions, form errors, a simulated 503, the resend dialog, the erased row, the privacy controls and the dashboard numbers. Results are scored by `ux_score.py`; the raw runs are `ux_baseline.json` and `ux_after.json`.
- The frame host needs the framing headers removed from the throwaway frontend's config; that change exists only in the scratch copy, not in the repository.

## Result

| | Weighted | Passed | Must failures |
|---|---|---|---|
| Baseline (HEAD) | 43% | 12 / 27 | M-02, M-04, A-01, A-02, S-01, P-01, P-02, D-01 |
| After | 100% | 27 / 27 | none |

15 checks changed from not-pass to pass, none the other way.

## Findings and fixes

| Check | Baseline | Fix |
|---|---|---|
| M-02 target size | 504 controls under 24 px (table text buttons 16 px high, 13 px checkboxes, the user-name link) | Global rule: buttons, links in headers and nav at least 24 px, checkboxes 24 px and not shrinkable. |
| M-03 phone taps | 99% of controls under 44 px | At 640 px and below, buttons, inputs, selects and nav links are 44 px tall. 5% remain under (inline links in text). |
| M-04 History on a phone | Status, Progress and Details were off screen to the right inside a scrolling table | Below 640 px each job is a card: id and group, message (wraps), status badge and "Sent: n / total", then the Details / Cancel buttons. The per-recipient table scrolls inside its own box. |
| A-01 / A-02 contrast | 256 nodes in dark theme (grey text 4.1:1 and 3.7:1, white on green 3.65:1, red 3.9:1), 6 in light theme (4.2:1 and 3.6:1) | Dark grey text lightened one step, green buttons one step darker (white on it is 5.4:1), red and green text lightened in dark theme, light-theme greys and the orange "unconfirmed" count darkened. Zero serious or critical axe findings in both themes on all 10 pages. |
| A-03 best practice | heading jump on the landing page; empty table header cells | Feature cards are h2, action columns have a visually hidden "Actions" heading. Zero findings of any impact. |
| A-07 reduced motion | No `prefers-reduced-motion` rule although spinners and transitions exist | Rule added: animation and transition durations collapse for people who ask for less motion. |
| A-10 toasts | The live region was only inserted together with a message, so screen readers often miss it | The region is always in the page. Inline form errors on Groups, Send and Bulk add carry `role="alert"`. |
| A-11 sign-in errors | The error was announced but the two fields did not say they were invalid | Fields get `aria-invalid` and `aria-describedby` pointing at the error. |
| S-01 503 | A busy or full database showed the raw code `storage_unavailable` in plain text | `api.ts` shows the server's own sentence ("... Nothing was saved; try again shortly.") for 503 and 429, with a generic fallback. It is announced. Unit-tested (`apiErrors.test.ts`). |
| P-01, P-02, P-03 privacy UI | Nothing on the website | New "Privacy and your data" card on the Profile page: how long history is kept (from the new `GET /api/privacy/info`, 0 = until deleted), a warning when the WhatsApp session is stored as a plain file, **Export my data** (downloads `GET /api/export`), and **Erase a person** (phone field, confirm dialog, then the result as an announced message). |
| D-01, D-02, D-03 dashboard | "Sent to WhatsApp (24h)" showed 234 against a true 284: it summed the newest 200 jobs | New `GET /api/jobs/summary` (scope `jobs:read`, so keys can use it too): exact `sent_24h`, `jobs_24h`, and `jobs_since` for any time (the browser sends the start of the user's day). Dashboard tiles and the soft-cap banner use it. Documented in `docs/API.md`; `check_api_docs` passes. |

Small extras found while looking: status badges showed `awaiting_approval` with the underscore (now "awaiting approval"); erased recipients are shown in italics with an explanatory tooltip.

## What already passed at baseline

No sideways scrolling on any page at any width (M-01); long names, emoji and links stay inside their boxes (M-06); 20-contact table usable on a phone (M-05); one h1, a main landmark, language, viewport tag and a distinct title on every page (A-04); a skip link that appears on focus (A-05); the current page marked (A-06); visible focus rings on the Send page controls (A-08); confirm dialogs are labelled alert dialogs, focus moves in, Tab stays inside, Escape closes and focus returns to the button (A-09); the erased row, the "partly accepted" badge and the Resend dialog (S-02, S-03); an empty group explains itself (S-04).

## Not covered, and limits

- **Real devices and screen readers.** The width tests run in a frame in desktop Chrome; touch behaviour, the on-screen keyboard, iOS Safari and actual screen readers (NVDA, VoiceOver) were not used. Axe finds roughly a third of accessibility problems; the rest needs a person.
- **Keyboard walk.** Tab order is checked by structure (skip link first, dialogs trap focus using dispatched key events), not by pressing Tab through every page.
- **Colour only.** Badges carry words; the contrast rules passed. Charts do not exist.
- **Not tested:** the Connect page's QR flow (needs a real WhatsApp pairing), loading and failed-network states of every page, zoom to 200% and text-size changes, right-to-left text, print styles.
- The phone card layout is CSS only; very long unbroken words in the message column rely on `break-words`.
- The `docs/API.md` section 7 question about the two uncommitted scripts is still open.

## Regression

smoke_sending 22/22, smoke_phone_time pass, wa_health 21/21, restart 15/15, agent_api 61/61, agent_send 36/36, history 23/23, status_resend 36/36, hardening 47/47, security 36/36, production_readiness 29/29, robustness 25/25, performance 20/20, privacy 19/19, vitest 27/27 (3 new), tsc clean, check_api_docs "API docs match the code".

## Addendum: visual refresh (same day)

A design pass on top of the 100% result, re-checked with the same 27-check suite (still 27/27) and vitest (32 tests, 5 new) and `tsc`:

- **Top bar:** brand mark and name, always-visible WhatsApp status pill (connected / pairing / not connected, links to Connect; text collapses to a dot below 1024 px), sticky header, clearer active link, "API" renamed "API keys".
- **Dashboard:** welcome line and a primary "New message" button; larger stat cards with icons and a one-line explanation; a "Recent activity" list of the last five sends with status and relative time; a "Getting started" checklist that ticks itself (connected, first group, first send); an amber "WhatsApp is not connected" banner with a Connect button.
- **Send:** live WhatsApp-style preview next to the form (message, who it goes to, pacing, do-not-message note); Send now / Schedule as a segmented control; pacing tucked into a collapsible line.
- **History:** filter chips with counts (All, Needs attention, Waiting, Finished); status labels without underscores.
- **Groups:** initials avatars and phone numbers shown as `+91 98765 43210`.
- Found and fixed while doing it: the global tap-target rule overrode `hidden` utilities (so the status pill and user name showed on phones); it now lives in the base layer. The tablet header overflowed by 102 px until the pill was compacted; the suite caught both.

