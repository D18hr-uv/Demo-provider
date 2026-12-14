import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

// E2E runs its own API (:8100) and web (:3100) against the *test* database, never dev data.
const TEST_DB = "postgresql+psycopg://aisw:aisw_local_only@localhost:5432/aisw_test";
// Uploaded files go to a separate, git-ignored folder, never the dev object store.
const E2E_STORAGE = path.resolve(__dirname, "../../storage/e2e");
// E2E runs its own LiveKit (:7890) and AI host worker, so it never touches the dev room server.
const LIVEKIT = { url: "ws://127.0.0.1:7890", api: "http://127.0.0.1:7890" };
const LIVEKIT_CONFIG = "port: 7890\nrtc:\n  tcp_port: 7891\n  udp_port: 7892\n";
const API_ENV = {
  APP_ENV: "test",
  DATABASE_URL: TEST_DB,
  CORS_ORIGINS: '["http://localhost:3100"]',
  STORAGE_DIR: E2E_STORAGE,
  MEETING_PROVIDER: "livekit",
  LIVEKIT_URL: LIVEKIT.url,
  LIVEKIT_API_URL: LIVEKIT.api,
  LIVEKIT_API_KEY: "devkey",
  LIVEKIT_API_SECRET: "secret",
  HOST_STEP_SECONDS: "3",
  // P10: the demo browser may open the E2E copy of the sample product.
  DEMO_SANDBOX_ORIGINS: '["http://127.0.0.1:8310"]',
};

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:3100",
    trace: "retain-on-failure",
    // Fake camera and microphone so the room and device check run headless.
    permissions: ["camera", "microphone"],
    launchOptions: {
      args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
    },
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
      testIgnore: /(meeting|browser-demo|investor(-a11y)?)\.spec\.ts/,
    },
    // The meeting tests run several browsers with live media: run them after the rest, so they
    // neither starve nor are starved by the other tests.
    {
      name: "meeting",
      use: { ...devices["Desktop Chrome"] },
      testMatch: /(meeting|browser-demo)\.spec\.ts/,
      dependencies: ["chromium"],
    },
    {
      // These reset the test database and seed it, so they run after everything else and one
      // project at a time (Playwright runs different files of one project in parallel).
      name: "a11y",
      use: { ...devices["Desktop Chrome"] },
      testMatch: /investor-a11y\.spec\.ts/,
      dependencies: ["meeting"],
    },
    {
      name: "investor",
      use: { ...devices["Desktop Chrome"], video: "on" },
      testMatch: /investor\.spec\.ts/,
      dependencies: ["a11y"],
    },
  ],
  webServer: [
    {
      command: `livekit-server --dev --bind 127.0.0.1 --config-body "${LIVEKIT_CONFIG}"`,
      url: LIVEKIT.api,
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      command:
        "uv run alembic upgrade head && uv run uvicorn app.main:create_app --factory --port 8100",
      cwd: "../../services/api",
      url: "http://localhost:8100/ready",
      env: API_ENV,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      // The AI host worker. It has no port; Playwright waits for its start-up line.
      command: "uv run python -m app.modules.meeting.host_worker",
      cwd: "../../services/api",
      env: API_ENV,
      wait: { stderr: /AI host worker .* started/ },
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      // P10: the sample product the AI host demos (synthetic data only).
      command: "uv run python -m app.sample_product",
      cwd: "../../services/api",
      env: { SAMPLE_PRODUCT_PORT: "8310" },
      url: "http://127.0.0.1:8310/",
      reuseExistingServer: false,
      timeout: 30_000,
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
