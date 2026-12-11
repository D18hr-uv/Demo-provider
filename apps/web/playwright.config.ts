import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

// E2E runs its own API (:8100) and web (:3100) against the *test* database, never dev data.
const TEST_DB = "postgresql+psycopg://aisw:aisw_local_only@localhost:5432/aisw_test";
// Uploaded files go to a separate, git-ignored folder, never the dev object store.
const E2E_STORAGE = path.resolve(__dirname, "../../storage/e2e");

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:3100", trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command:
        "uv run alembic upgrade head && uv run uvicorn app.main:create_app --factory --port 8100",
      cwd: "../../services/api",
      url: "http://localhost:8100/ready",
      env: {
        APP_ENV: "test",
        DATABASE_URL: TEST_DB,
        CORS_ORIGINS: '["http://localhost:3100"]',
        STORAGE_DIR: E2E_STORAGE,
      },
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: "npx next dev --port 3100",
      url: "http://localhost:3100",
      env: { API_INTERNAL_URL: "http://localhost:8100" },
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
