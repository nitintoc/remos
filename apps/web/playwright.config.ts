import { defineConfig } from "@playwright/test";

// Browser tests (SPEC.md 13.1). They need the whole stack: Postgres, the API and the web app.
// E2E_BASE_URL defaults to the dev web server. Without a running API the tests are skipped.
export default defineConfig({
  testDir: "./e2e",
  // Two at a time: with more, browsers, the CAD analyzer and sandbox boxes compete for a laptop's
  // CPU and script runs hit their 10 second limit. The AI test is best run on its own.
  workers: 2,
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    channel: process.env.E2E_CHANNEL ?? "msedge",
  },
  projects: [
    { name: "wide", use: { viewport: { width: 1360, height: 900 } } },
    { name: "phone", use: { viewport: { width: 390, height: 844 } } },
  ],
});
