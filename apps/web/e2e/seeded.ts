import { execFileSync } from "node:child_process";
import path from "node:path";
import type { Page } from "@playwright/test";

// P11: specs that start from the seeded synthetic businesses on a clean TEST database.
export const TEST_DB = "postgresql://aisw:aisw_local_only@localhost:5432/aisw_test";
const API_DIR = path.resolve(__dirname, "../../../services/api");

/** Empty every table of the test database, then seed the two synthetic businesses. */
export function resetAndSeed() {
  execFileSync("psql", [
    TEST_DB,
    "-q",
    "-v",
    "ON_ERROR_STOP=1",
    "-c",
    "SET client_min_messages = warning; DO $$ DECLARE t text; BEGIN FOR t IN SELECT tablename FROM pg_tables " +
      "WHERE schemaname = 'public' AND tablename <> 'alembic_version' LOOP " +
      "EXECUTE format('TRUNCATE %I CASCADE', t); END LOOP; END $$;",
  ]);
  execFileSync("uv", ["run", "python", "-m", "app.seeds.demo"], {
    cwd: API_DIR,
    env: {
      ...process.env,
      APP_ENV: "local", // the seed refuses other environments; the database is the test one
      DATABASE_URL: TEST_DB.replace("postgresql://", "postgresql+psycopg://"),
      STORAGE_DIR: path.resolve(API_DIR, "../../storage/e2e"),
      DEMO_SANDBOX_ORIGINS: '["http://127.0.0.1:8310"]',
    },
    stdio: "pipe",
  });
}

export async function signInFounder(page: Page) {
  await page.goto("/login");
  await page.getByLabel(/^Email/).fill("founder@example.test");
  await page.getByLabel(/^Password/).fill("local-demo-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByLabel("Active tenant").waitFor();
}
