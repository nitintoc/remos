import { expect, test, type Page } from "@playwright/test";

// M3 step 4 in the browser: a workflow is built step by step on the routing sheet, an email can
// only go to the sender of the request, and switching on waits until its agent is on.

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
  return origin;
}

test("a workflow is built step by step and switched on once its agent is on", async ({ page }) => {
  const origin = await newShop(page);
  const agent = await page.request.post("/api/agents", {
    headers: { Origin: origin },
    data: { definition: { name: "Writer", job: "Write a short quote email.", outputs: [
      { name: "subject", label: "Subject", type: "text" }, { name: "body", label: "Email text", type: "text" }] } },
  });
  expect(agent.status()).toBe(201);
  const writer = (await agent.json()) as { lineage_id: string };

  await page.goto("/workflows");
  await expect(page.getByText("No workflows yet. Describe a job, or build one step by step.")).toBeVisible();
  await page.getByRole("button", { name: "Build step by step" }).click();
  await page.getByLabel("Name", { exact: true }).first().fill("Quotes");

  // Op 10: the agent writes the quote from the request text.
  await page.getByRole("button", { name: "Add the first step" }).click();
  const editor = page.getByRole("region", { name: "Selected step" });
  await editor.getByLabel("Name", { exact: true }).fill("Write the quote");
  await editor.getByRole("combobox", { name: "Agent", exact: true }).selectOption({ label: "Writer (off)" });
  await editor.getByLabel("Input name").fill("message");
  await editor.getByRole("button", { name: "Add input" }).click();
  await editor.getByRole("combobox", { name: "message", exact: true }).selectOption({ label: "Request: Request text" });

  // Op 20: send it, to the sender of the request.
  await editor.getByRole("button", { name: "Add a step after this one" }).click();
  await editor.getByLabel("Name", { exact: true }).fill("Approve and send");
  await editor.getByRole("combobox", { name: "Who does it" }).selectOption("action");
  await expect(editor.getByText("Outside actions always ask before anything is sent.")).toBeVisible();
  await editor.getByRole("combobox", { name: "To", exact: true }).selectOption({ label: "10 Write the quote: Email text" });
  await expect(editor.getByText(/may only go to the sender of the request/)).toBeVisible();
  await editor.getByRole("combobox", { name: "To", exact: true }).selectOption({ label: "Request: Sender" });
  await editor.getByRole("combobox", { name: "Subject", exact: true }).selectOption({ label: "10 Write the quote: Subject" });
  await editor.getByRole("combobox", { name: "Text", exact: true }).selectOption({ label: "10 Write the quote: Email text" });
  await expect(editor.getByText(/may only go to the sender/)).toHaveCount(0);

  const sheet = page.getByRole("region", { name: "Steps" });
  await expect(sheet.getByRole("row")).toHaveCount(3);
  await expect(sheet.getByRole("cell", { name: "Action" })).toBeVisible();

  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved as version 1" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Switch on Writer first" })).toBeDisabled();

  const on = await page.request.put(`/api/agents/${writer.lineage_id}/active`, { headers: { Origin: origin }, data: { version: 1 } });
  expect(on.status()).toBe(200);
  await page.getByRole("button", { name: "Back to the list" }).click();
  await page.getByRole("button", { name: "Edit Quotes" }).click();
  await page.getByRole("button", { name: "Switch on", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Quotes is on." })).toBeVisible();
  await expect(page.getByRole("button", { name: "This version is on." })).toBeDisabled();
});
