import { expect, test, type Page } from "@playwright/test";

// M3 step 3 in the browser: the Agents page starts empty, the form refuses a price as a result
// (prices come from tools, rule 6), a saved agent is off until switched on. Running an agent with
// the AI is checked in the backend tests and by hand ("Try it" needs the AI on this computer).

test.beforeEach(async ({ request }) => {
  const health = await request.get("/api/health").catch(() => null);
  test.skip(!health?.ok(), "The API is not running. Start Postgres, the API and the web app first.");
});

async function newShop(page: Page) {
  const origin = new URL(test.info().project.use.baseURL ?? "http://localhost:3000").origin;
  const r = await page.request.post("/api/auth/new-shop", {
    headers: { Origin: origin },
    data: {
      shop_name: "Huber Präzision", work_description: "", machines: "", biggest_time_loss: "",
      email: `owner-${Date.now()}-${Math.random().toString(16).slice(2, 6)}@example.com`,
      display_name: "Anna Huber", password: "correct horse battery",
    },
  });
  expect(r.status()).toBe(201);
}

test("an agent is created in the form, a price result is refused, and it starts off", async ({ page }) => {
  await newShop(page);
  await page.goto("/agents");
  await expect(page.getByText("No agents yet.")).toBeVisible();

  await page.getByRole("button", { name: "Create agent" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Quote writer");
  await page.getByLabel("Job").fill("Write a short quote email in the language of the request.");
  await page.getByLabel("Machines").check();
  await page.getByLabel("Result 1 label").fill("Price");
  await page.getByLabel("Result 1 name").fill("price");
  await page.getByLabel("Result 1 format").selectOption("number");
  await page.getByLabel("Result 1 unit").fill("EUR");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/an agent cannot give back a price/)).toBeVisible();

  await page.getByLabel("Result 1 label").fill("Email text");
  await page.getByLabel("Result 1 name").fill("body");
  await page.getByLabel("Result 1 format").selectOption("text");
  await page.getByRole("button", { name: "Save" }).click();

  const card = page.getByRole("listitem").filter({ hasText: "Quote writer" });
  await expect(card.getByText(/Version 1 · Off/)).toBeVisible();
  await card.getByRole("switch", { name: "Quote writer is on" }).check();
  await expect(card.getByRole("status")).toHaveText("Quote writer is on.");
  await expect(card.getByText(/Version 1 · On/)).toBeVisible();
  // A newly saved agent opens with "Try it", ready for a first run.
  await expect(card.getByRole("region", { name: "Try it" }).getByRole("button", { name: "Run" })).toBeVisible();
  await card.getByRole("button", { name: "Close" }).click();
  await expect(card.getByRole("button", { name: "Try it" })).toBeVisible();
});
