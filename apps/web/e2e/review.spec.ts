import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

// M3 step 6 in the browser: Home's four views, and the review screen with the picture of the part
// and the live price (44 → 52 minutes gives 148.80 → 163.20, M3 done-when). Needs the API, the
// worker and the sandbox; no AI: the time comes from a small script tool, so it can be checked.

const BLOCK = path.resolve(__dirname, "../../../backend/tests/fixtures/step/block_4_holes.step");
const PRICE_CODE = `def run(material, minutes_per_part, machine_rate, setup_hours, setup_rate, quantity,
        outside_services, margin):
    machine = minutes_per_part / 60 * machine_rate
    setup = setup_hours * setup_rate / quantity
    each = (material + machine + setup + outside_services) * (1 + margin / 100)
    return {"price_per_part": round(each, 2), "total": round(each * quantity, 2)}
`;
const num = (name: string, unit: string, label?: string) => ({ name, label: label ?? name, type: "number", unit });

test.beforeEach(async ({ request }) => {
  const health = await request.get("/api/health").catch(() => null);
  test.skip(!health?.ok(), "The API is not running. Start Postgres, the API, the worker, the sandbox and the web app first.");
});

async function post(page: Page, url: string, data: unknown, headers: Record<string, string>) {
  const r = await page.request.post(url, { headers, data });
  expect(r.status(), await r.text()).toBeLessThan(300);
  return r.json() as Promise<Record<string, string>>;
}

async function shopWaitingForReview(page: Page) {
  const origin = new URL(test.info().project.use.baseURL ?? "http://localhost:3000").origin;
  const headers = { Origin: origin };
  await post(page, "/api/auth/new-shop", {
    shop_name: "Huber Präzision", work_description: "", machines: "", biggest_time_loss: "",
    email: `owner-${Date.now()}-${Math.random().toString(16).slice(2, 6)}@example.com`,
    display_name: "Anna Huber", password: "correct horse battery",
  }, headers);
  expect((await page.request.post("/api/ai/intro-seen", { headers })).status()).toBe(204);

  const time = await post(page, "/api/tools", {
    origin: "python",
    code: "def run(parts):\n    return {\"minutes\": 44}\n",
    definition: { name: "Machining time", description: "Minutes per part.", inputs: [num("parts", "pcs", "Parts")], outputs: [num("minutes", "min", "Minutes")] },
  }, headers);
  const price = await post(page, "/api/tools", {
    origin: "python",
    code: PRICE_CODE,
    definition: {
      name: "Price per part", description: "Section 9.3.",
      inputs: [num("material", "EUR"), num("minutes_per_part", "min"), num("machine_rate", "EUR/h"), num("setup_hours", "h"),
        num("setup_rate", "EUR/h"), num("quantity", "pcs"), num("outside_services", "EUR"), num("margin", "%")],
      outputs: [num("price_per_part", "EUR", "Price per part"), num("total", "EUR", "Total")],
    },
  }, headers);
  const workflow = await post(page, "/api/workflows", {
    name: "Quotes",
    definition: {
      schema: 1, trigger: { type: "request" },
      steps: [
        { key: "a1", op: 10, name: "Estimate the machining time", type: "tool", uses: time.lineage_id, ask: "always", in: { parts: { value: 1 } } },
        {
          key: "a2", op: 20, name: "Calculate the price", type: "tool", uses: price.lineage_id, ask: "never",
          in: {
            minutes_per_part: "a1.minutes", material: { value: 38 }, machine_rate: { value: 90 }, setup_hours: { value: 3 },
            setup_rate: { value: 75 }, quantity: { value: 25 }, outside_services: { value: 11 }, margin: { value: 20 },
          },
        },
      ],
    },
  }, headers);
  const upload = await page.request.post("/api/files", {
    headers: { ...headers, "X-File-Name": "LP-30.step", "Content-Type": "model/step" },
    data: readFileSync(BLOCK),
  });
  expect(upload.status()).toBe(201);
  const file = (await upload.json()) as { file_id: string };
  const runId = crypto.randomUUID();
  await post(page, `/api/workflows/${workflow.lineage_id}/runs`, {
    run_id: runId, mode: "test", version_id: workflow.id,
    request: { text: "Angebot bitte", sender: "einkauf@weber.example", subject: "Anfrage LP-30", cad_file: file.file_id },
  }, headers);
  return runId;
}

test("the review screen shows the part and a live price, and keeps the reason", async ({ page }) => {
  const runId = await shopWaitingForReview(page);
  await page.goto(`/runs/${runId}`);
  await page.getByRole("link", { name: "Review Estimate the machining time" }).click({ timeout: 60_000 });

  await expect(page.getByRole("heading", { level: 1, name: "Estimate the machining time" })).toBeVisible();
  // The part: drawn where the browser can, and the holes the analyzer found, in any case.
  await expect(page.getByTestId("part-canvas").or(page.getByText("This browser cannot show 3D here."))).toBeVisible({ timeout: 60_000 });
  const holes = page.getByRole("button", { name: "4 × Ø10 mm, through" });
  await holes.click();
  await expect(holes).toHaveAttribute("aria-pressed", "true");

  await expect(page.getByTestId("preview-price_per_part")).toHaveText(/148\.8 EUR/, { timeout: 30_000 });
  await page.getByRole("button", { name: "Change", exact: true }).click();
  await page.getByLabel("Minutes (min)").fill("52");
  await expect(page.getByTestId("preview-price_per_part")).toHaveText(/163\.2 EUR.*was 148\.8 EUR/, { timeout: 30_000 });
  await expect(page.getByTestId("preview-total")).toHaveText(/4080 EUR/);

  await page.getByRole("button", { name: "Save change" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Say why" })).toHaveText("Say why, so the next person understands.");
  await page.getByLabel("Reason").fill("Deep pocket, two setups.");
  await page.getByRole("button", { name: "Save change" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Your change is saved." })).toBeVisible();

  await page.goto(`/runs/${runId}`);
  await expect(page.getByRole("status").filter({ hasText: "Done" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("163.2 EUR").first()).toBeVisible();
});

test("Home has four views, and a new shop sees its setup steps", async ({ page }) => {
  await shopWaitingForReview(page);  // a test run only: the shop does not count as running yet
  await page.goto("/home");
  const tabs = page.getByRole("tab");
  await expect(tabs).toHaveText(["Overview", /Pending approvals/, "Decisions", "Actions"]);
  await expect(page.getByRole("heading", { name: "Get Huber Präzision ready" })).toBeVisible();

  await tabs.first().focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: /Pending approvals/ })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("tab", { name: "Decisions" }).click();
  await expect(page.getByRole("heading", { name: "AI" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Human" })).toBeVisible();
  await expect(page.getByText("No decisions yet.")).toHaveCount(2);  // test runs are not shown
  await page.getByRole("tab", { name: "Actions" }).click();
  await expect(page.getByText("No actions yet.")).toHaveCount(2);
});
