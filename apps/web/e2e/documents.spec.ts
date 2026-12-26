import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

// M2 step 7: documents are read by the real reader, typed and searched for facts by the real
// local AI, and a suggestion changes nothing until it is accepted. Needs the API with the
// document reader and the local AI; skipped otherwise. Slow: run on its own, one worker.

const FIXTURES = path.resolve(__dirname, "../../../doc-reader/tests/fixtures");
const STEP = path.resolve(__dirname, "../../../backend/tests/fixtures/step/block_4_holes.step");
const MINUTES = 60_000;

test.beforeEach(async ({ request }) => {
  const health = await request.get("/api/health").catch(() => null);
  test.skip(!health?.ok(), "The API is not running. Start Postgres, the API and the web app first.");
});

function origin(): string {
  return new URL(test.info().project.use.baseURL ?? "http://localhost:3000").origin;
}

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

async function addMaterial(page: Page, name: string, price: string) {
  const r = await page.request.post("/api/assets", {
    headers: { Origin: origin() },
    data: { kind: "material", name, data: { price_per_kg: price } },
  });
  expect(r.status()).toBe(201);
}

test("an order is read and searched, and its price changes C45 only when accepted", async ({ page }) => {
  test.setTimeout(12 * MINUTES);
  await newShop(page);
  await addMaterial(page, "C45", "2.10");
  await page.goto("/assets");
  const docs = page.getByRole("region", { name: "Documents" });
  const materials = page.getByRole("region", { name: "Materials" });

  await page.locator("#document-files").setInputFiles(path.join(FIXTURES, "po_text.pdf"));
  const row = docs.getByRole("row", { name: /po_text\.pdf/ });
  await expect(row).toContainText("Purchase order", { timeout: 6 * MINUTES }); // read, then typed

  // The fact appears by itself, without reloading the page.
  const found = docs.getByRole("listitem", { name: /^Material C45:/ });
  await expect(found).toContainText("2.35", { timeout: 5 * MINUTES });
  await expect(found).toContainText("(now 2.10)");
  await expect(found).toContainText("C45 (1.0503)");
  await expect(materials.getByRole("row", { name: /C45/ })).toContainText("2.10"); // nothing changed yet

  // What was read, and searching it.
  await row.getByRole("button", { name: /What was read/ }).click();
  await expect(page.getByRole("region", { name: /What was read from po_text\.pdf/ })).toContainText("PO-4471");
  await page.getByLabel("Search").fill("1.0503");
  await expect(docs.getByRole("row", { name: /po_text\.pdf/ })).toContainText("Page 1: ");
  await page.getByLabel("Search").fill("");

  await found.getByRole("button", { name: /^Accept/ }).click();
  await expect(page.getByText("C45 is updated.")).toBeVisible();
  const c45 = materials.getByRole("row", { name: /C45/ });
  await expect(c45).toContainText("2.35");
  await c45.getByRole("button", { name: /History/ }).click();
  await expect(page.getByRole("region", { name: /History of C45/ })).toContainText("2.10"); // the old price stays
});

test("a damaged file says why it cannot be read and can still be downloaded", async ({ page }) => {
  test.setTimeout(6 * MINUTES);
  await newShop(page);
  await page.goto("/assets");
  const docs = page.getByRole("region", { name: "Documents" });
  await page.locator("#document-files").setInputFiles(path.join(FIXTURES, "damaged.pdf"));
  const row = docs.getByRole("row", { name: /damaged\.pdf/ });
  await expect(row).toContainText("Cannot be read: the file is damaged", { timeout: 5 * MINUTES });
  await expect(row.getByRole("button", { name: /Read again/ })).toHaveCount(0); // it would fail again
  const href = await row.getByRole("link", { name: "damaged.pdf" }).getAttribute("href");
  expect((await page.request.get(href!)).status()).toBe(200);
});

test("a STEP file is a CAD model without being read", async ({ page }) => {
  test.setTimeout(4 * MINUTES);
  await newShop(page);
  await page.goto("/assets");
  const docs = page.getByRole("region", { name: "Documents" });
  await page.locator("#document-files").setInputFiles({
    name: "bracket.step",
    mimeType: "model/step",
    buffer: (await import("node:fs")).readFileSync(STEP),
  });
  const row = docs.getByRole("row", { name: /bracket\.step/ });
  await expect(row).toContainText("CAD model", { timeout: 3 * MINUTES });
  await expect(row.getByRole("button", { name: /What was read/ })).toHaveCount(0);
});
