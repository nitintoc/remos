import { expect, test, type Page } from "@playwright/test";

// M2 step 2 in the browser: "Your AI is ready" opens once over Home; the AI page shows
// status, answers a test question (real local AI when it runs), cancels, and has the
// drawings switch. Answers on a processor take 10–30 seconds, so the answer test waits long.

test.beforeEach(async ({ request }) => {
  const health = await request.get("/api/health").catch(() => null);
  test.skip(!health?.ok(), "The API is not running. Start Postgres, the API and the web app first.");
});

const origin = () => new URL(test.info().project.use.baseURL ?? "http://localhost:3000").origin;

async function newShop(page: Page) {
  const r = await page.request.post("/api/auth/new-shop", {
    headers: { Origin: origin() },
    data: {
      shop_name: "Huber Präzision",
      work_description: "",
      machines: "",
      biggest_time_loss: "",
      email: `owner-${Date.now()}-${Math.random().toString(16).slice(2, 6)}@example.com`,
      display_name: "Anna Huber",
      password: "correct horse battery",
    },
  });
  expect(r.status()).toBe(201);
}

async function localState(page: Page): Promise<string> {
  const r = await page.request.get("/api/ai/status");
  return ((await r.json()) as { local: { state: string } }).local.state;
}

test("the AI page opens over Home the first time only", async ({ page }) => {
  await newShop(page);
  const ready = (await localState(page)) === "ready";
  await page.goto("/home");
  const intro = page.getByRole("dialog");
  await expect(intro).toBeVisible();
  await expect(intro.getByRole("heading", { level: 1 })).toHaveText(
    ready
      ? "Your AI is ready. It runs on this computer. Nothing leaves your shop."
      : "Your AI is not ready yet. It runs on this computer. Nothing leaves your shop.",
  );
  await intro.getByRole("button", { name: "Continue" }).click();
  await expect(intro).toBeHidden();

  await page.reload();
  await expect(page.getByLabel("What should run by itself?")).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("link", { name: "Open AI" }).click();
  await expect(page.getByRole("heading", { name: "AI", level: 1 })).toBeVisible();
});

test("the owner switches drawings inside and outside", async ({ page }) => {
  await newShop(page);
  expect((await page.request.post("/api/ai/intro-seen", { headers: { Origin: origin() } })).status()).toBe(204);
  await page.goto("/ai");
  const sw = page.getByRole("switch", { name: "Keep drawings and CAD files on this computer" });
  await expect(sw).toBeChecked(); // a new shop keeps drawings inside
  await sw.uncheck();
  await expect(page.getByText("Saved.")).toBeVisible();
  await expect(page.getByText(/^Off\. Drawings, CAD files and document text may go to an outside AI provider/)).toBeVisible();
  await page.reload();
  await expect(sw).not.toBeChecked();
  await sw.check();
  await expect(page.getByText(/^On\. Drawings, CAD files/)).toBeVisible();
});

test("the test question is answered, or the page says why not", async ({ page }) => {
  test.setTimeout(240_000);
  await newShop(page);
  const state = await localState(page);
  await page.goto("/ai");
  await page.getByRole("button", { name: "Ask a test question" }).click();
  if (state === "ready") {
    await expect(page.getByRole("status").filter({ hasText: "AI is working" })).toBeVisible();
    await expect(page.getByText(/^Answered in .* seconds\.$/)).toBeVisible({ timeout: 200_000 });
  } else {
    const testArea = page.getByRole("region", { name: "Test" });
    await expect(testArea.getByRole("alert")).toContainText("The AI on this computer is not answering.");
  }
});

test("a question can be cancelled", async ({ page }) => {
  test.setTimeout(120_000);
  await newShop(page);
  test.skip((await localState(page)) !== "ready", "The local AI is not running.");
  await page.goto("/ai");
  await page.getByRole("button", { name: "Ask a test question" }).click();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText("Cancelled. Nothing was kept.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Ask a test question" })).toBeVisible();
});
