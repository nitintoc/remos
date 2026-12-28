import { expect, test, type Page } from "@playwright/test";

// M3 step 7 in the browser: a job described on Home becomes a draft; the new agent is created in
// its own form, then the workflow opens in the builder and is saved as version 1, off. When the AI
// cannot draft, the builder opens empty. The AI's answers are simulated here (route mocking); the
// server side of drafting is tested in backend/tests/test_workflow_draft.py.

test.beforeEach(async ({ request }) => {
  const health = await request.get("/api/health").catch(() => null);
  test.skip(!health?.ok(), "The API is not running. Start Postgres, the API and the web app first.");
});

async function newShop(page: Page) {
  const origin = new URL(test.info().project.use.baseURL ?? "http://localhost:3000").origin;
  const r = await page.request.post("/api/auth/new-shop", {
    headers: { Origin: origin },
    data: {
      shop_name: "Huber Präzision", work_description: "", machines: "", biggest_time_loss: "Writing quotes for drilled plates",
      email: `owner-${Date.now()}-${Math.random().toString(16).slice(2, 6)}@example.com`,
      display_name: "Anna Huber", password: "correct horse battery",
    },
  });
  expect(r.status()).toBe(201);
  // The AI intro on Home is tested in ai.spec.ts; here it would cover the text field.
  expect((await page.request.post("/api/ai/intro-seen", { headers: { Origin: origin } })).status()).toBe(204);
}

const TEXT = { type: "text", unit: null };
// Simulated: what the server sends back once the AI's draft holds.
const DRAFT = {
  name: "Quotes",
  definition: {
    schema: 1,
    trigger: { type: "request" },
    steps: [
      { key: "a1", op: 10, name: "Write the quote", type: "agent", uses: "new:writer", in: { message: "trigger.text" }, ask: "unsure",
        instruction: "Write a short quote email.", context: [] },
      { key: "a2", op: 20, name: "Approve and send", type: "action", uses: "send_email",
        in: { to: "trigger.sender", subject: "a1.subject", body: "a1.body" }, ask: "always" },
    ],
  },
  new_agents: [{
    ref: "writer",
    definition: {
      name: "Quote writer", job: "Write a short quote email from the request.", tools: [], asset_kinds: [], ask: "unsure", provider: null,
      outputs: [{ name: "subject", label: "Subject", ...TEXT }, { name: "body", label: "Email text", ...TEXT }],
    },
  }],
  new_tools: [],
  problems: [],
};

test("a job described on Home becomes a draft; its new agent is made first, then it is saved off", async ({ page }) => {
  await newShop(page);
  let asked = "";
  await page.route("**/api/workflows/draft/ai", async (route) => {
    asked = (route.request().postDataJSON() as { description: string }).description;
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(DRAFT) });
  });

  await page.goto("/home");
  await page.getByRole("button", { name: /Your idea/ }).click();
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("heading", { name: "Draft: Quotes" })).toBeVisible();
  expect(asked).toBe("Writing quotes for drilled plates");
  await expect(page.getByRole("row", { name: /Write the quote Quote writer New Agent/ })).toBeVisible();

  // Nothing is made yet; the builder waits until the new agent exists.
  const agents = await page.request.get("/api/agents");
  expect(((await agents.json()) as { items: unknown[] }).items).toHaveLength(0);
  await expect(page.getByRole("button", { name: "Create the new agents and tools first" })).toBeDisabled();

  // The draft survives a reload of the tab.
  await page.reload();
  await page.getByRole("button", { name: "Create Quote writer" }).click();
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Quote writer");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Made", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Open in builder" }).click();
  await expect(page.getByRole("heading", { name: "New workflow" })).toBeVisible();
  await expect(page.getByLabel("Name", { exact: true }).first()).toHaveValue("Quotes");
  await expect(page.getByRole("cell", { name: "Quote writer" })).toBeVisible();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved as version 1. It is off until you switch it on.")).toBeVisible();

  const list = await page.request.get("/api/workflows");
  const items = ((await list.json()) as { items: { name: string; active_version: number | null }[] }).items;
  expect(items).toEqual([expect.objectContaining({ name: "Quotes", active_version: null })]);
});

test("when the AI cannot draft, the builder opens empty and says so", async ({ page }) => {
  await newShop(page);
  // Simulated: two drafts that did not hold.
  await page.route("**/api/workflows/draft/ai", (route) =>
    route.fulfill({ status: 502, contentType: "application/json", body: JSON.stringify({ error: { code: "workflow_draft_invalid", fields: [] } }) }),
  );
  await page.goto("/workflows");
  await page.getByRole("button", { name: "Draft it" }).click();
  await expect(page.getByText("Describe the job first.")).toBeVisible();
  await page.getByLabel("Describe a job").fill("Quote drilled plates.");
  await page.getByRole("button", { name: "Draft it" }).click();
  await expect(page.getByText("The AI could not draft a workflow that holds. Build it step by step instead.")).toBeVisible();
  await expect(page.getByText("No steps yet.")).toBeVisible();
});

test("the agent form is filled in from words and nothing is saved", async ({ page }) => {
  await newShop(page);
  // Simulated: the AI's filled-in form.
  await page.route("**/api/agents/draft/ai", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ definition: DRAFT.new_agents[0]!.definition }) }),
  );
  await page.goto("/agents");
  await page.getByRole("button", { name: /Create agent|New agent/ }).first().click();
  await page.getByLabel("Describe it, and the AI fills in the form").fill("Write a short quote email.");
  await page.getByRole("button", { name: "Fill in the form" }).click();
  await expect(page.getByText("Filled in. Check every field, then save.")).toBeVisible();
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Quote writer");
  const agents = await page.request.get("/api/agents");
  expect(((await agents.json()) as { items: unknown[] }).items).toHaveLength(0);
});

test("when the AI on this computer is too slow, the builder opens empty and says why", async ({ page }) => {
  await newShop(page);
  // Simulated: the local AI ran past its time limit.
  await page.route("**/api/workflows/draft/ai", (route) =>
    route.fulfill({ status: 504, contentType: "application/json", body: JSON.stringify({ error: { code: "ai_too_slow", fields: [] } }) }),
  );
  await page.goto("/workflows");
  // A new shop has only the AI on this computer: no choice to make, and nothing leaves the shop.
  await expect(page.getByLabel("Which AI drafts it")).toHaveCount(0);
  await page.getByLabel("Describe a job").fill("Find the holes in the STEP file and estimate the drilling time.");
  await page.getByRole("button", { name: "Draft it" }).click();
  await expect(page.getByText(/^The AI on this computer took too long to draft this/)).toBeVisible();
  await expect(page.getByText("No steps yet.")).toBeVisible();
});
