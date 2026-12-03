import path from "node:path"
import { defineConfig, devices } from "@playwright/test"

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  use: { ...devices["Desktop Chrome"], baseURL: "http://127.0.0.1:9878", trace: "retain-on-failure" },
  webServer: {
    command: "uv run --locked --no-env-file python -m tests.serve_e2e",
    cwd: path.resolve(import.meta.dirname, ".."),
    url: "http://127.0.0.1:9878/readyz",
    timeout: 60_000,
  },
})
