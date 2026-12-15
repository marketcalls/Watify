# Browser end-to-end flows (Playwright)

The specs live in `frontend/e2e/`. `run_e2e.sh` starts a throwaway backend (18990, empty temp database, no WhatsApp link) and a throwaway frontend (18991, own build folder `.next-e2e`) and runs them in the installed Chrome. The live app is never touched and nothing is sent.

Flows: create the owner account, wrong then right password, signed-out redirects, group + person with consent, schedule a send through the confirm dialog (Escape closes it) and see it in History, profile privacy tools, public hero.

## Run

    bash evals/e2e/run_e2e.sh

`E2E_CHANNEL=chromium` uses Playwright's own browser instead (`npx playwright install chromium` once).
