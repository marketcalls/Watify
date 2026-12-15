import { expect, test, type Page } from "@playwright/test";

// The main owner flows, in order, against a throwaway backend (see evals/e2e/run_e2e.sh). The first test
// creates the owner account, so the database must start empty. No message is ever sent to WhatsApp: the
// send test schedules for tomorrow and the backend has no linked phone.
const USER = "e2e-owner";
const PASS = "E2e-Flow-Pass-2026-xQ7";
const GROUP = `e2e-crew-${Date.now() % 100000}`;

test.describe.configure({ mode: "serial" });

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(USER);
  await page.getByLabel("Password").fill(PASS);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/dashboard/);
}

test("the first visit creates the owner account and opens the dashboard", async ({ page }) => {
  await page.goto("/register");
  await page.getByLabel("Username").fill(USER);
  await page.getByLabel("Password", { exact: true }).fill(PASS);
  await page.getByLabel(/Confirm/i).fill(PASS);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/dashboard/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("a wrong password is refused with a sentence, the right one signs in", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill(USER);
  await page.getByLabel("Password").fill("not-the-password-123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(page).toHaveURL(/login/);
  await signIn(page);
});

test("pages that need a sign-in send a signed-out visitor to the login page", async ({ page }) => {
  for (const path of ["/dashboard", "/groups", "/send", "/history", "/api-keys"]) {
    await page.goto(path);
    await expect(page).toHaveURL(/login/);
  }
});

test("a group is created and a person is added with a consent record", async ({ page }) => {
  await signIn(page);
  await page.goto("/groups");
  await page.getByLabel("New group").fill(GROUP);
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page.getByRole("button", { name: new RegExp(GROUP) }).first().click();
  await page.getByLabel("Name", { exact: true }).fill("Priya");
  await page.getByLabel("Phone", { exact: false }).first().fill("+919876500101");
  await page.getByRole("button", { name: "Add contact" }).click();
  await expect(page.getByText("Priya")).toBeVisible();
});

test("a send is scheduled for later through the confirm dialog and shows in history", async ({ page }) => {
  await signIn(page);
  await page.goto("/send");
  const select = page.locator("select").first();
  await expect(select.locator("option", { hasText: GROUP })).toHaveCount(1);
  await select.selectOption({ label: await select.locator("option", { hasText: GROUP }).innerText() });
  await page.getByLabel(/Message/i).first().fill("e2e promo: hello from the test");
  await page.getByRole("button", { name: "Schedule", exact: true }).click();
  const when = new Date(Date.now() + 36 * 3600 * 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  const local = `${when.getFullYear()}-${pad(when.getMonth() + 1)}-${pad(when.getDate())}T${pad(when.getHours())}:${pad(when.getMinutes())}`;
  await page.getByLabel("Date and time to send").fill(local);
  await page.getByRole("button", { name: "Schedule send" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await page.getByRole("button", { name: "Schedule send" }).click();
  await dialog.getByRole("button", { name: "Schedule it" }).click();
  await page.goto("/history");
  await expect(page.getByText(/e2e promo/).first()).toBeVisible();
});

test("the profile page offers the data export and the erase tool, the API keys page loads", async ({ page }) => {
  await signIn(page);
  await page.goto("/profile");
  await expect(page.getByRole("heading", { name: "Export my data" })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Erase/i }).first()).toBeVisible();
  await page.goto("/api-keys");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});
