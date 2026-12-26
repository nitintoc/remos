import { expect, test } from "@playwright/test";

// M2 step 3 in the browser: the Tools page lists both groups and says plainly what is not
// built yet. Testing and switching tools are checked with the first real tool (steps 5 and 6).

test.beforeEach(async ({ request }) => {
  const health = await request.get("/api/health").catch(() => null);
  test.skip(!health?.ok(), "The API is not running. Start Postgres, the API and the web app first.");
});

test("a new shop has no tools of its own yet", async ({ page }) => {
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
  await page.goto("/tools");
  await expect(page.getByRole("heading", { name: "Tools", level: 1 })).toBeVisible();
  await expect(page.getByRole("region", { name: "Made in your shop" })).toContainText("No tools yet.");
  await expect(page.getByRole("region", { name: "Built in" })).toContainText("The CAD analyzer arrives");
  await expect(page.getByRole("button", { name: "Create tool" })).toBeDisabled();
});
