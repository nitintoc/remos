import { expect, test, type Page } from "@playwright/test";

// M1 done-when, in the browser: editing a machine creates a new version and the old one stays
// visible; pasted rows are previewed and errors name the row and column.

test.beforeEach(async ({ request }) => {
  const health = await request.get("/api/health").catch(() => null);
  test.skip(!health?.ok(), "The API is not running. Start Postgres, the API and the web app first.");
});

async function newShop(page: Page) {
  const origin = new URL(test.info().project.use.baseURL ?? "http://localhost:3000").origin;
  const r = await page.request.post("/api/auth/new-shop", {
    headers: { Origin: origin },
    data: {
      shop_name: "Huber Präzision",
      work_description: "",
      machines: "Hermle C42, DMG Mori NLX 2500",
      biggest_time_loss: "",
      email: `owner-${Date.now()}-${Math.random().toString(16).slice(2, 6)}@example.com`,
      display_name: "Anna Huber",
      password: "correct horse battery",
    },
  });
  expect(r.status()).toBe(201);
  await page.goto("/assets");
  await expect(page.getByRole("heading", { name: "Assets", level: 1 })).toBeVisible();
}

test("editing a machine keeps the earlier version", async ({ page }) => {
  await newShop(page);
  const machines = page.getByRole("region", { name: "Machines" });
  const row = machines.getByRole("row", { name: /Hermle C42/ });
  await expect(row).toContainText("Missing");

  await machines.getByRole("button", { name: "Edit: Hermle C42" }).click();
  const form = page.getByRole("form", { name: "Edit Hermle C42" });
  await form.getByLabel("Max rpm").fill("fast");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form.getByText("Enter a number, like 95,50.")).toBeVisible(); // the field says what is wrong

  await form.getByLabel("Max rpm").fill("18000");
  await form.getByLabel("€ per hour").fill("95,50");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved. The earlier version stays in the history.")).toBeVisible();
  await expect(row).toContainText("18000");
  await expect(row).toContainText("95.50");

  await machines.getByRole("button", { name: "History: Hermle C42" }).click();
  const history = page.getByRole("region", { name: "History of Hermle C42" });
  await expect(history.getByText("Version 2")).toBeVisible();
  await expect(history.getByText("Current")).toBeVisible();
  const first = history.getByRole("listitem").filter({ hasText: "Version 1" });
  await expect(first).toContainText("Missing"); // the old version is unchanged and visible
  await expect(first).toContainText("Anna Huber");
});

test("pasted rows are checked before saving, naming row and column", async ({ page }) => {
  await newShop(page);
  const tools = page.getByRole("region", { name: "Consumable tools" });
  await tools.getByRole("button", { name: "Paste from Excel" }).click();
  const box = page.getByLabel("Rows from Excel");
  await box.fill("Bezeichnung\tDurchmesser (mm)\tBestand\tMeldebestand\nVHM-Fräser 6\t6\t3\t5\nBohrer 8,5\tacht\t10\t4\n");
  await page.getByRole("button", { name: "Check rows" }).click();
  await expect(page.getByText("1 row needs a fix.", { exact: false })).toBeVisible();
  await expect(page.getByText("Row 3, Durchmesser (mm): Enter a number, like 95,50.")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Save/ })).toHaveCount(0);

  await box.fill("Bezeichnung\tDurchmesser (mm)\tBestand\tMeldebestand\nVHM-Fräser 6\t6\t3\t5\nBohrer 8,5\t8,5\t10\t4\n");
  await page.getByRole("button", { name: "Check rows" }).click();
  await expect(page.getByText("2 rows are ready.")).toBeVisible();
  await page.getByRole("button", { name: "Save 2 rows" }).click();
  await expect(page.getByText("2 rows saved.")).toBeVisible();
  const low = tools.getByRole("row", { name: /VHM-Fräser 6/ });
  await expect(low).toContainText("Reorder");
  await expect(tools.getByRole("row", { name: /Bohrer 8,5/ })).not.toContainText("Reorder");
});

test("documents are stored, programs are refused, wages stay hidden until asked", async ({ page }) => {
  await newShop(page);
  const docs = page.getByRole("region", { name: "Documents" });
  const input = page.locator("#document-files");
  const big = Buffer.concat([Buffer.from("%PDF-1.7\n"), Buffer.alloc(12 * 1024 * 1024, 32), Buffer.from("\n%%EOF\n")]);
  await input.setInputFiles({ name: "Zeichnung Halter.pdf", mimeType: "application/pdf", buffer: big });
  await expect(page.getByText("Zeichnung Halter.pdf is stored.")).toBeVisible();
  const row = docs.getByRole("row", { name: /Zeichnung Halter\.pdf/ });
  await expect(row).toContainText("Waiting to be read"); // this test server has no document reader

  // The whole 12 MB file arrives (the web server must not cut it), and comes back as a download.
  const href = await row.getByRole("link", { name: "Zeichnung Halter.pdf" }).getAttribute("href");
  const got = await page.request.get(href!);
  expect(got.status()).toBe(200);
  expect((await got.body()).length).toBe(big.length);

  await input.setInputFiles({ name: "rechnung.pdf", mimeType: "application/pdf", buffer: Buffer.from("MZ\x90\x00program") });
  await expect(page.getByText("rechnung.pdf: This type of file is not supported.", { exact: false })).toBeVisible();

  const people = page.getByRole("region", { name: "People" });
  await expect(people.getByRole("button", { name: "Show wages" })).toBeVisible();
  await expect(people.getByRole("region", { name: "Wages" })).toHaveCount(0);
});
