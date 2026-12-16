import { defineConfig, devices } from "@playwright/test";

// Targets E2E_BASE_URL (default the dev server on localhost:3000). evals/e2e/run_e2e.sh starts a throwaway
// backend and frontend and sets it. E2E_CHANNEL=chrome uses the installed Chrome, so no browser download is
// needed; without it, run `npx playwright install chromium` once.
export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], ...(process.env.E2E_CHANNEL ? { channel: process.env.E2E_CHANNEL } : {}) },
    },
  ],
});
