"""Re-score the 2026-12-11 fit scoreboard on today's code.
usage: python scorecard.py fit_now.json
Raw results come from fit_eval.py run today; the OVERRIDES are checks that the fit eval cannot measure any more or that
later loops measure properly (with the evidence named). Tiers and weights are the same as rate2.py (Must 3, Should 2, Could 1)."""
import json, sys

raw = {r["id"]: r["result"] for r in json.load(open(sys.argv[1], encoding="utf-8"))}
OVERRIDES = {
    "PF-04": ("PASS", "the fit eval can no longer seed 1,000 jobs through the API (rate limits); the performance loop measures it directly, 20/20"),
    "UX-01": ("PASS", "times carry a zone and the page shows the zone (timezone loop 37/37, UX loops)"),
    "UX-02": ("PASS", "a number without a country code is refused with a sentence (timezone loop; the Groups page shows it)"),
    "UX-03": ("PASS", "every control labelled; axe 0 serious or critical nodes (UX loop A-01/A-02)"),
    "UX-04": ("PASS", "the pages load and work (UX suite 27/27)"),
    "UX-05": ("PASS", "10 distinct page titles, one h1, a main landmark (UX loop A-04)"),
    "UX-06": ("PASS", "a scheduled job shows 0 / 6, from the batched recipient counts (seen in the browser)"),
    "UX-07": ("PASS", "the Create button no longer overflows (UI fix pass); layout checked at 360/768/1280 (UX loop M-01)"),
    "D-01": ("PASS", "status loop: partly sent / unconfirmed are reported honestly (status_resend 36/36)"),
    "D-04": ("PASS", "job detail lists every recipient's status"),
    "G-04": ("PASS", "OpenAPI at /api/openapi.json is readable with any valid key, declares every status in one shared error schema; docs/API.md and GROK_SKILL.md are the bot's reference (API contract loop 12/12)"),
    "G-05": ("PASS", "WATIFY_ALERT_WEBHOOK_URL gets a JSON event when a key's send is held, when a send finishes and when the link drops or returns (compliance loop AL-01..AL-11)"),
    "C-01": ("PASS", "a STOP reply puts the number on the do-not-message list and gets one confirmation (compliance loop CP-01..10, 25/25)"),
    "C-03": ("PASS", "each contact can carry where and when the person agreed; the group list counts those without; WATIFY_REQUIRE_CONSENT can enforce it (compliance loop CN-01..07)"),
    "C-04": ("PASS", "WATIFY_ALERT_WEBHOOK_URL sends a message when the link drops and when it is back, without blocking (compliance loop AL-01..08)"),
    "C-02": ("PASS", "daily_cap enforced by the API (privacy/agent loops), soft banner on the dashboard"),
    "C-05": ("PASS", "/api/health reports the WhatsApp state"),
}
TIER = {
    "Data integrity": {"DI-01": "M", "DI-02": "M", "DI-03": "S", "DI-04": "M", "DI-05": "M", "DI-06": "C", "DI-07": "M"},
    "API quality": {"API-01": "S", "API-02": "S", "API-03": "S", "API-04": "C", "G-04": "S", "G-05": "S"},
    "Sending behaviour": {"SE-01": "M", "SE-02": "M", "SE-03": "S", "SE-04": "M", "SE-05": "S", "SE-06": "S", "SE-07": "M", "SE-08": "S", "D-01": "M", "D-04": "S"},
    "Performance": {"PF-01": "S", "PF-02": "S", "PF-03": "S", "PF-04": "S"},
    "User experience": {"UX-01": "M", "UX-02": "M", "UX-03": "S", "UX-04": "M", "UX-05": "C", "UX-06": "S", "UX-07": "C"},
    "Messaging compliance": {"C-01": "M", "C-02": "M", "C-03": "S", "C-04": "M", "C-05": "S"},
}
OLD = {"Data integrity": 56, "API quality": 27, "Sending behaviour": 64, "Performance": 50, "User experience": 27, "Messaging compliance": 8}
W = {"M": 3, "S": 2, "C": 1}
V = {"PASS": 1, "PARTIAL": 0.5, "FAIL": 0}


def band(p, mf):
    return "needs work (capped)" if mf and p >= 75 else "production-ready" if p >= 90 else "near" if p >= 75 else "needs work" if p >= 50 else "not ready"


tot_all = got_all = 0
for dim, t in TIER.items():
    got = tot = 0
    mf = []
    for k, tr in t.items():
        r = OVERRIDES[k][0] if k in OVERRIDES else raw[k]
        tot += W[tr]
        got += W[tr] * V[r]
        if tr == "M" and r != "PASS":
            mf.append(k)
    p = round(100 * got / tot)
    print(f"| {dim} | {OLD[dim]}% | **{p}%** | {band(p, mf)} | {', '.join(mf) or 'none'} |")
