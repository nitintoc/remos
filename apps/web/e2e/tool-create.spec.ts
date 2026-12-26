import { expect, test, type Page } from "@playwright/test";

// M2 step 5 in the browser: a person creates a tool from a Python script, the page reads its
// inputs and outputs, refuses to save when they do not match, tests it in the sandbox, saves it,
// confirms a test and edits it into version 2. Running scripts needs the dev sandbox; without it
// those tests are skipped. The AI way is checked with the AI answer replaced in the browser
// (simulated: page.route), because a real local draft takes one to two minutes.

const SCRIPT = [
  "def run(length_mm, width_mm, thickness_mm, density):",
  "    weight_kg = length_mm * width_mm * thickness_mm * density / 1000000",
  '    return {"weight_kg": round(weight_kg, 2)}',
  "",
].join("\n");

test.beforeEach(async ({ request }) => {
  const health = await request.get("/api/health").catch(() => null);
  test.skip(!health?.ok(), "The API is not running. Start Postgres, the API and the web app first.");
});

function origin() {
  return new URL(test.info().project.use.baseURL ?? "http://localhost:3000").origin;
}

// Next.js keeps its own empty role="alert" (the route announcer); the page's alerts are the others.
function alertOn(page: Page) {
  return page.locator('[role="alert"]:not(#__next-route-announcer__)');
}

async function newShop(page: Page) {
  const r = await page.request.post("/api/auth/new-shop", {
    headers: { Origin: origin() },
    data: {
      shop_name: "Huber Präzision", work_description: "", machines: "", biggest_time_loss: "",
      email: `owner-${Date.now()}-${Math.random().toString(16).slice(2, 6)}@example.com`,
      display_name: "Anna Huber", password: "correct horse battery",
    },
  });
  expect(r.status()).toBe(201);
}

async function skipWithoutSandbox(page: Page) {
  const r = await page.request.post("/api/tools/draft/try", {
    headers: { Origin: origin() },
    data: {
      definition: { name: "Probe", description: "", inputs: [], outputs: [{ name: "ok", label: "ok", type: "yes_no" }] },
      code: 'def run():\n    return {"ok": True}\n',
      inputs: {},
    },
  });
  test.skip(r.status() === 503, "The sandbox is not running. Start it with deploy/dev/sandbox-wsl.sh.");
  expect(r.status()).toBe(200);
}

async function pasteScript(page: Page, code: string) {
  await page.goto("/tools");
  await page.getByRole("button", { name: "Create tool" }).click();
  await expect(page.getByRole("heading", { name: "Create a tool", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: "Paste or write" }).click();
  await expect(page.getByRole("heading", { name: "New tool", level: 1 })).toBeVisible();
  await page.getByLabel("Python script").fill(code);
  await page.getByRole("button", { name: "Read inputs and outputs from script" }).click();
  await expect(page.getByText("Inputs and outputs read from the script. Check each unit.")).toBeVisible();
}

test("a Python script becomes a tool: read, test, save, confirm, switch on", async ({ page }) => {
  await newShop(page);
  await skipWithoutSandbox(page);
  await pasteScript(page, SCRIPT);

  // Read from the script, with units guessed from the names; density has none yet.
  await expect(page.getByLabel("Input 1 name in script")).toHaveValue("length_mm");
  await expect(page.getByLabel("Input 1 unit")).toHaveValue("mm");
  await expect(page.getByLabel("Input 4 name in script")).toHaveValue("density");
  await expect(page.getByLabel("Input 4 unit")).toHaveValue("");
  await page.getByLabel("Name", { exact: true }).fill("Stock weight");
  await page.getByLabel("What does it do?").fill("Weight of a rectangular plate.");

  // Saving with a missing unit is refused and says which one.
  await page.getByRole("button", { name: "Save tool" }).click();
  await expect(alertOn(page)).toContainText("Some inputs or outputs are not complete. Nothing was saved.");
  await expect(alertOn(page)).toContainText("a number needs a unit");
  await page.getByLabel("Input 4 unit").fill("g/cm³");

  // Test it in the sandbox before saving.
  const test = page.getByRole("region", { name: "Test it" });
  await test.getByLabel("length (mm)").fill("200");
  await test.getByLabel("width (mm)").fill("100");
  await test.getByLabel("thickness (mm)").fill("20");
  await test.getByLabel("density (g/cm³)").fill("7.85");
  await test.getByRole("button", { name: "Run test" }).click();
  // Each run starts a fresh sandbox box; with several browser tests at once this laptop is slow.
  await expect(test.getByText("3.14 kg")).toBeVisible({ timeout: 60_000 });

  await page.getByRole("button", { name: "Save tool" }).click();
  const own = page.getByRole("region", { name: "Made in your shop" });
  await expect(own.getByText("Stock weight", { exact: true })).toBeVisible();
  await expect(own.getByRole("switch", { name: "Stock weight on" })).toBeDisabled();

  // Back on the list, the new tool's test panel is open.
  const panel = own.getByRole("region", { name: "Test with your own example" });
  await panel.getByLabel("length (mm)").fill("200");
  await panel.getByLabel("width (mm)").fill("100");
  await panel.getByLabel("thickness (mm)").fill("20");
  await panel.getByLabel("density (g/cm³)").fill("7.85");
  await panel.getByRole("button", { name: "Run" }).click();
  await expect(panel.getByRole("heading", { name: "Result: check each value" })).toBeVisible({ timeout: 60_000 });
  await panel.getByRole("button", { name: "Confirm this result" }).click();
  await expect(panel.getByText("Test confirmed. You can switch the tool on now.")).toBeVisible({ timeout: 60_000 });
  await own.getByRole("switch", { name: "Stock weight on" }).check();
  await expect(own.getByText("Stock weight is on.")).toBeVisible();
});

test("names that do not match the script are refused, in words", async ({ page }) => {
  await newShop(page);
  await pasteScript(page, SCRIPT);
  await page.getByLabel("Name", { exact: true }).fill("Stock weight");
  await page.getByLabel("Input 4 unit").fill("g/cm³");
  await page.getByLabel("Input 2 name in script").fill("breite_mm");
  await page.getByRole("button", { name: "Save tool" }).click();
  const alert = alertOn(page);
  await expect(alert).toContainText("The inputs and outputs listed do not match the script. Nothing was saved.");
  await expect(alert).toContainText("breite_mm is listed here, but the script does not use it.");
  await expect(alert).toContainText("width_mm is in the script, but not listed here.");

  // A script with an import outside the standard library cannot be read.
  await page.getByLabel("Python script").fill("import numpy\n\n" + SCRIPT);
  await page.getByRole("button", { name: "Read inputs and outputs from script" }).click();
  await expect(alertOn(page)).toContainText("numpy is not available.");
});

test("editing a tool saves version 2 and leaves version 1 on", async ({ page }) => {
  await newShop(page);
  await skipWithoutSandbox(page);
  await pasteScript(page, SCRIPT);
  await page.getByLabel("Name", { exact: true }).fill("Stock weight");
  await page.getByLabel("Input 4 unit").fill("g/cm³");
  await page.getByRole("button", { name: "Save tool" }).click();
  const own = page.getByRole("region", { name: "Made in your shop" });
  await expect(own.getByText("Version 1 · Not tested")).toBeVisible();

  await own.getByRole("button", { name: "Edit Stock weight" }).click();
  await expect(page.getByRole("heading", { name: "Stock weight: version 2", level: 1 })).toBeVisible();
  await expect(page.getByLabel("Python script")).toHaveValue(SCRIPT);
  await page.getByLabel("Python script").fill(SCRIPT.replace("round(weight_kg, 2)", "round(weight_kg, 3)"));
  await page.getByRole("button", { name: "Save tool" }).click();
  await expect(own.getByText("Version 2 · Not tested")).toBeVisible();
});

test("the AI way: the working screen can be cancelled, and an AI that is off says so", async ({ page }) => {
  await newShop(page);
  await page.goto("/tools");
  await page.getByRole("button", { name: "Create tool" }).click();
  await page.getByRole("button", { name: "Write the tool" }).click();
  await expect(page.getByText("Describe the calculation first.")).toBeVisible();

  // Simulated: the AI never answers, so the person cancels.
  await page.route("**/api/tools/draft/ai", () => undefined);
  await page.getByRole("button", { name: /^Stock weight of a plate/ }).click();
  await page.getByRole("button", { name: "Write the tool" }).click();
  await expect(page.getByText("Working out inputs, outputs and the script.", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText("Cancelled. Nothing was saved.")).toBeVisible();

  // Simulated: the AI on this computer is not answering.
  await page.unroute("**/api/tools/draft/ai");
  await page.route("**/api/tools/draft/ai", (route) =>
    route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ error: { code: "ai_unavailable", fields: [] } }) }),
  );
  await page.getByRole("button", { name: "Write the tool" }).click();
  await expect(page.getByText("The AI on this computer is not answering.", { exact: false })).toBeVisible();
});
