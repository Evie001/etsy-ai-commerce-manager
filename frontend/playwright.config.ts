import { defineConfig } from "@playwright/test";

// Expects the stack to be running against a disposable database. Use scripts/e2e.ps1.
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  workers: 1,
  // The JUnit file is evidence for the Launch Readiness checks (backend/app/services/readiness.py).
  reporter: process.env.E2E_JUNIT ? [["list"], ["junit", { outputFile: process.env.E2E_JUNIT }]] : [["list"]],
  use: {
    baseURL: process.env.E2E_URL ?? "http://localhost:3000",
    channel: process.env.CI ? undefined : "chrome",
    viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure",
  },
});
