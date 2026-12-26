import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

// M2 step 6 in the browser: the Tools page lists the CAD analyzer under "Built in". A person
// tests it on their own STEP file, checks the values, confirms, and only then switches it on.

const STEP = path.join(__dirname, "..", "..", "..", "backend", "tests", "fixtures", "step");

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

async function openAnalyzer(page: Page) {
  await page.goto("/tools");
  const builtIn = page.getByRole("region", { name: "Built in" });
  await expect(builtIn.getByText("CAD analyzer", { exact: true })).toBeVisible();
  await builtIn.getByRole("button", { name: "Test" }).click();
  return builtIn;
}

async function uploadPart(page: Page, file: string) {
  await page.getByText("Upload a STEP file").click();
  await page.locator('input[type="file"][accept=".step,.stp"]').setInputFiles({
    name: file, mimeType: "model/step", buffer: readFileSync(path.join(STEP, file)),
  });
  await expect(page.getByText(`${file} is stored.`)).toBeVisible();
}

test("a new shop has the CAD analyzer, switched off until a test is confirmed", async ({ page }) => {
  await newShop(page);
  await page.goto("/tools");
  await expect(page.getByRole("heading", { name: "Tools", level: 1 })).toBeVisible();
  await expect(page.getByRole("region", { name: "Made in your shop" })).toContainText("No tools yet.");
  const builtIn = page.getByRole("region", { name: "Built in" });
  await expect(builtIn.getByText("CAD analyzer", { exact: true })).toBeVisible();
  const toggle = builtIn.getByRole("switch", { name: "CAD analyzer on" });
  await expect(toggle).not.toBeChecked();
  await expect(toggle).toBeDisabled();
  await expect(builtIn).toContainText("Confirm a test before switching it on.");
  await expect(page.getByRole("button", { name: "Create tool" })).toBeEnabled();
});

test("test the analyzer on a block, confirm the result, switch it on", async ({ page }) => {
  await newShop(page);
  const builtIn = await openAnalyzer(page);
  await uploadPart(page, "block_4_holes.step");
  await page.getByRole("button", { name: "Run" }).click();

  const panel = page.getByRole("region", { name: "Test with your own example" });
  await expect(panel.getByRole("heading", { name: "Result: check each value" })).toBeVisible({ timeout: 60_000 });
  await expect(panel.getByLabel("Volume (cm³)")).toHaveValue(/^113\.7/);
  await expect(panel.getByLabel("Size 1")).toHaveValue("100");
  await expect(panel.getByLabel("Holes, row 1, Diameter")).toHaveValue("10");
  await expect(panel.getByLabel("Holes, row 1, Count")).toHaveValue("4");
  await expect(panel.getByLabel("Holes, row 1, Through")).toHaveValue("yes");

  // A wrong value is refused and named; nothing is switched on.
  await panel.getByLabel("Bodies (pcs)").fill("2");
  await panel.getByRole("button", { name: "Confirm this result" }).click();
  // Confirming runs the analyzer again on the server.
  await expect(panel.getByRole("alert")).toContainText("Different from the tool's result: Bodies.", { timeout: 60_000 });
  await expect(builtIn.getByRole("switch", { name: "CAD analyzer on" })).toBeDisabled();

  await panel.getByLabel("Bodies (pcs)").fill("1");
  await panel.getByRole("button", { name: "Confirm this result" }).click();
  await expect(panel.getByText("Test confirmed.")).toBeVisible({ timeout: 60_000 });

  const toggle = builtIn.getByRole("switch", { name: "CAD analyzer on" });
  await expect(toggle).toBeEnabled();
  await toggle.check();
  await expect(builtIn.getByText("CAD analyzer is on.")).toBeVisible();
  await expect(builtIn).toContainText("Version 1 · On.");
  await toggle.uncheck();
  await expect(builtIn.getByText("CAD analyzer is off.")).toBeVisible();
});

test("what the analyzer could not measure is said in words", async ({ page }) => {
  await newShop(page);
  await openAnalyzer(page);
  await uploadPart(page, "block_edge_cut.step");
  await page.getByRole("button", { name: "Run" }).click();
  const warnings = page.getByRole("list", { name: "What the tool could not measure" });
  await expect(warnings).toContainText("1 round face is not a plain hole", { timeout: 60_000 });
});

test("a damaged STEP file is explained", async ({ page }) => {
  await newShop(page);
  await openAnalyzer(page);
  await uploadPart(page, "damaged.step");
  await page.getByRole("button", { name: "Run" }).click();
  await expect(page.getByRole("region", { name: "Built in" }).getByRole("alert")).toContainText("This STEP file cannot be read.", { timeout: 60_000 });
});
