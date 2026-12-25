import { expect, test } from "@playwright/test";

// M0 done-when: a new user can create a shop, log out and log in again.

test.beforeEach(async ({ request }) => {
  const health = await request.get("/api/health").catch(() => null);
  test.skip(!health?.ok(), "The API is not running. Start Postgres, the API and the web app first.");
});

test("create a shop, log out and log in again", async ({ page }) => {
  const email = `owner-${Date.now()}-${Math.random().toString(16).slice(2, 6)}@example.com`;
  const password = "correct horse battery";

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Agentic operating system for manufacturing" })).toBeVisible();
  await page.getByRole("link", { name: "New user" }).click();

  // Question 1 is required.
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("Enter a name to continue.");

  await page.getByLabel("What is your machine shop called?").fill("Huber Präzision");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Prototypes and small batches" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Which machines do you run?").fill("2 Hermle C42, a DMG Mori NLX and an old Haas");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("What takes too much of your time?").fill("Writing quotes");
  await page.getByRole("button", { name: "Continue" }).click();

  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Your name").fill("Anna Huber");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Open my dashboard" }).click();

  await expect(page).toHaveURL(/\/home$/);
  // The AI page opens over the dashboard the first time (section 11.4).
  const intro = page.getByRole("dialog");
  await expect(intro.getByRole("heading", { level: 1 })).toContainText("It runs on this computer. Nothing leaves your shop.");
  await intro.getByRole("button", { name: "Continue" }).click();
  await expect(intro).toBeHidden();
  await expect(page.getByRole("heading", { name: "Get Huber Präzision ready" })).toBeVisible();
  await expect(page.getByText("3 machines added. Details are missing.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Your idea: Writing quotes" })).toBeVisible();

  const menu = page.getByRole("button", { name: "Menu" });
  if (await menu.isVisible()) await menu.click();
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/$/);

  await page.goto("/home");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByRole("heading", { name: "Get Huber Präzision ready" })).toBeVisible();
});

test("wrong password says so in plain words", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("nobody@example.com");
  await page.getByLabel("Password").fill("wrong password");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("do not match");
});
