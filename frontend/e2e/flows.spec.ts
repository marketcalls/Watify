import { type Cookie, expect, test, type Page } from "@playwright/test";

// The main owner flows, in order, against a throwaway backend (see evals/e2e/run_e2e.sh). The first test
// creates the owner account, so the database must start empty. No message is ever sent to WhatsApp: the
// send test schedules for tomorrow and the backend has no linked phone.
const USER = "e2e-owner";
const PASS = "E2e-Flow-Pass-2026-xQ7";
const GROUP = `e2e-crew-${Date.now() % 100000}`;

test.describe.configure({ mode: "serial" });

// The login route allows 5 sign-ins a minute. Sign in through the form once, then reuse that session's cookies,
// so adding a test never trips the limit.
let session: Cookie[] | null = null;

async function signIn(page: Page) {
  if (session) {
    await page.context().addCookies(session);
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/dashboard/);
    return;
  }
  await page.goto("/login");
  await page.getByLabel("Username").fill(USER);
  await page.getByLabel("Password").fill(PASS);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/dashboard/);
  session = await page.context().cookies();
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

test("a person is found across groups by name and by number, and removed from one group", async ({ page }) => {
  await signIn(page);
  await page.goto("/groups");
  await page.getByText(GROUP, { exact: true }).first().click();
  await page.getByLabel("Name", { exact: true }).fill("Findme Tester");
  await page.getByLabel("Phone", { exact: false }).first().fill("+919876500202");
  await page.getByRole("button", { name: "Add contact" }).click();
  await expect(page.getByText("Findme Tester").first()).toBeVisible();

  const search = page.getByLabel("Find a person in any group");
  await search.fill("findme");
  const removeBtn = page.getByRole("button", { name: `Remove Findme Tester from ${GROUP}` });
  await expect(removeBtn).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: /match/ })).toBeVisible();

  await search.fill("98765 00202");
  await expect(removeBtn).toBeVisible();

  // Phone width: no sideways scrolling, and the buttons are at least 44 px tall (the UX loop's rule).
  await page.setViewportSize({ width: 360, height: 640 });
  await search.fill("findme");
  await expect(removeBtn).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect((await removeBtn.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  expect((await page.getByRole("button", { name: `Open group ${GROUP}` }).boundingBox())!.height).toBeGreaterThanOrEqual(44);
  await page.setViewportSize({ width: 1280, height: 720 });

  await search.fill("zzzz-nobody");
  await expect(page.getByText("Nobody matches.")).toBeVisible();

  await search.fill("findme");
  await removeBtn.click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Remove" }).click();
  await expect(page.getByText("Nobody matches.")).toBeVisible();
  // Priya, who was not searched for, is still in the group.
  await search.fill("priya");
  await expect(page.getByRole("button", { name: `Remove Priya from ${GROUP}` })).toBeVisible();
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
