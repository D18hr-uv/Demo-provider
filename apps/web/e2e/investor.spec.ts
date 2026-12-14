import { execFileSync } from "node:child_process";
import path from "node:path";
import { chromium, expect, type Locator, type Page, test } from "@playwright/test";

// P11-04: the 10-minute investor script (spec "Investor demo"), end to end on a clean reset of
// the seeded synthetic businesses. Each run starts from an empty database, so three runs in a
// row prove repeatability (scripts/investor-run.sh).
const TEST_DB = "postgresql://aisw:aisw_local_only@localhost:5432/aisw_test";
const API_DIR = path.resolve(__dirname, "../../../services/api");
const MAILPIT = "http://localhost:8025";
const field = (scope: Page | Locator, label: string | RegExp) =>
  scope.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });

function resetAndSeed() {
  execFileSync("psql", [
    TEST_DB,
    "-v",
    "ON_ERROR_STOP=1",
    "-c",
    "DO $$ DECLARE t text; BEGIN FOR t IN SELECT tablename FROM pg_tables " +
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

test("the investor script runs end to end on a clean reset", async ({ page, baseURL }) => {
  test.setTimeout(240_000);
  resetAndSeed();
  const run = Date.now();

  // Minute 0-1: one platform, two businesses configured without code.
  await page.goto("/login");
  await field(page, /^Email/).fill("founder@example.test");
  await field(page, /^Password/).fill("local-demo-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  const switcher = field(page, "Active tenant");
  await expect(switcher).toContainText("Northstar Flow");
  await expect(switcher).toContainText("BrightPath Academy");
  const tenants = (await (await page.request.get("/api/v1/tenants")).json()).data as {
    id: string;
    name: string;
  }[];
  const tenantId = tenants.find((t) => t.name === "Northstar Flow")!.id;
  await switcher.selectOption(tenantId);
  const h = { "X-Tenant-ID": tenantId };
  const get = async (p: string) => {
    const r = await page.request.get(p, { headers: h });
    expect(r.ok(), `${p}: ${await r.text()}`).toBeTruthy();
    return (await r.json()).data;
  };
  await expect(page.getByTestId("synthetic-badge")).toBeVisible();
  await page.getByRole("link", { name: "Business", exact: true }).click();
  await expect(page.getByRole("main").getByText("Northstar Flow").first()).toBeVisible();

  // Minute 1-2: a cited answer from approved knowledge, then an honest abstention.
  await page.getByRole("link", { name: "Knowledge", exact: true }).click();
  const ask = page.getByRole("form", { name: "Ask a question" });
  await field(ask, "Question").fill("How long does a typical rollout take?");
  await ask.getByRole("button", { name: "Ask" }).click();
  const result = page.getByTestId("ask-result");
  await expect(result).toContainText("two to four weeks");
  await expect(result.getByRole("link").first()).toBeVisible();
  await field(ask, "Question").fill("Can it fly a helicopter?");
  await ask.getByRole("button", { name: "Ask" }).click();
  await expect(result).toContainText("Not enough evidence");

  // Minute 2-3: a lead with provenance, research evidence and an explained score.
  const leads = (await get("/api/v1/leads?limit=100")) as {
    id: string;
    contact: { full_name: string; email: string | null };
  }[];
  let scored: string | null = null;
  for (const l of leads) {
    const s = await page.request.get(`/api/v1/leads/${l.id}/scores`, { headers: h });
    const body = s.ok() ? (await s.json()).data : null;
    if (Array.isArray(body) ? body.length > 0 : Boolean(body)) {
      scored = l.id;
      break;
    }
  }
  expect(scored, "a seeded lead has a score").not.toBeNull();
  await page.goto(`/leads/${scored}`);
  await expect(page.getByTestId("score-headline")).toBeVisible();
  await expect(page.getByTestId("score-criteria")).toBeVisible();

  // Minute 3-4: governance — a waiting action is approved with a recorded decision.
  await page.getByRole("link", { name: "Approvals", exact: true }).click();
  const card = page.getByTestId("approval-card").first();
  await expect(card).toContainText("needs a person's approval");
  await card.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByTestId("approval-card")).toHaveCount(0);

  // Minute 4-5: a local test email, read back from Mailpit; a reply updates the CRM; a STOP
  // reply makes any further message a deterministic denial.
  const mailLead = leads.find((l) => l.contact.email && l.id !== scored)!;
  await page.goto(`/leads/${mailLead.id}`);
  await page.getByRole("button", { name: "Email", exact: true }).click();
  await expect(page.getByTestId("provider-mode").first()).toHaveText("LOCAL — Mailpit test inbox");
  const subject = `Investor run ${run}`;
  await field(page, "Subject").fill(subject);
  await field(page, "Message").fill("Hi,\n\nCould approvals be simpler for your team?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByTestId("message-status").first()).toHaveText("Delivered to local inbox", {
    timeout: 15_000,
  });
  const q = encodeURIComponent(`subject:"${subject}"`);
  const found = await (await page.request.get(`${MAILPIT}/api/v1/search?query=${q}`)).json();
  expect(found.messages).toHaveLength(1);
  const reply = page.getByRole("form", { name: "Simulate reply" });
  await field(reply, "Reply text").fill("Sounds good, tell me more");
  await reply.getByRole("button", { name: "Receive reply" }).click();
  await expect(page.getByTestId("thread")).toContainText("Interested");
  await field(reply, "Reply text").fill("STOP");
  await reply.getByRole("button", { name: "Receive reply" }).click();
  await expect(page.getByTestId("opted-out")).toBeVisible();
  const denied = await page.request.post(
    `/api/v1/conversations/${page.url().split("/").pop()}/messages`,
    { headers: h, data: { subject: "Again", body: "Hello?" } },
  );
  expect(denied.status()).toBe(422);
  expect(await denied.text()).toMatch(/opt|suppress|consent/i);

  // Minute 5-7: a guest books the seeded demo and the AI host presents the sample product.
  const demo = ((await get("/api/v1/demos")) as { id: string; status: string }[]).find(
    (d) => d.status === "published",
  )!;
  const put = await page.request.put("/api/v1/scheduling/availability", {
    headers: h,
    data: {
      timezone: "Asia/Kolkata",
      weekly: Object.fromEntries(
        ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map((d) => [d, [["00:00", "24:00"]]]),
      ),
      buffer_minutes: 0,
      min_notice_minutes: 10,
      booking_window_days: 14,
    },
  });
  expect(put.ok(), await put.text()).toBeTruthy();
  const link = await get(`/api/v1/demos/${demo.id}/booking-link`);
  const key = (link.url as string).split("/").pop()!;
  const slots = (await (await page.request.get(`/api/v1/public/book/${key}`)).json()).data.slots;
  const guest = leads.find(
    (l) => l.contact.email && l.id !== scored && l.id !== mailLead.id,
  )!.contact;
  const booked = await page.request.post(`/api/v1/public/book/${key}`, {
    headers: { "Idempotency-Key": `investor-${run}` },
    data: {
      start_at: slots[0].start_at,
      name: guest.full_name,
      email: guest.email,
      timezone: "Asia/Kolkata",
    },
  });
  expect(booked.ok(), await booked.text()).toBeTruthy();
  const joinUrl = (await booked.json()).data.join_url as string;
  const sessionId = ((await get("/api/v1/demo-sessions")) as { id: string }[])[0].id;
  execFileSync("psql", [
    TEST_DB,
    "-c",
    `UPDATE demo_sessions SET start_at = now() + interval '15 seconds', ` +
      `end_at = now() + interval '31 minutes' WHERE id = '${sessionId}'`,
  ]);

  const browser = await chromium.launch({
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
  });
  const ctx = await browser.newContext({
    baseURL,
    permissions: ["camera", "microphone"],
    recordVideo: { dir: test.info().outputPath("guest-video") },
  });
  const g = await ctx.newPage();
  await g.goto(joinUrl);
  await field(g, "Your name (shown to the host)").fill(guest.full_name);
  await g.getByRole("checkbox").check();
  await g.getByRole("button", { name: "Join the lobby" }).click();
  await g.getByRole("button", { name: "Go to the room" }).click({ timeout: 30_000 });
  await g.getByRole("button", { name: "Enter the room" }).click();
  await expect(g.getByTestId("room-disclosure")).toContainText("is an AI assistant");
  const caption = g.getByTestId("browser-caption");
  const seen = new Set<string>();
  await expect
    .poll(
      async () => {
        const t = (await caption.count()) ? await caption.textContent() : null;
        if (t) seen.add(t);
        return seen.size;
      },
      { timeout: 120_000, intervals: [100] },
    )
    .toBeGreaterThanOrEqual(3);
  await field(g, "Your question").fill("How long does a typical rollout take?");
  await g.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(g.locator('[data-kind="answer"]').first()).toContainText("two to four weeks", {
    timeout: 20_000,
  });

  // A person can take over at any time.
  await page.goto(`/demo-sessions/${sessionId}/room?role=cohost`);
  await page.getByRole("button", { name: "Enter the room" }).click();
  await expect(page.getByRole("button", { name: "Take over from the AI" })).toBeVisible({
    timeout: 20_000,
  });

  // Minute 7-8: end; the report and its CRM update.
  await page.getByRole("button", { name: "Leave" }).click();
  const ended = await page.request.post(`/api/v1/demo-sessions/${sessionId}/end`, {
    headers: h,
    data: {},
  });
  expect(ended.ok(), await ended.text()).toBeTruthy();
  await ctx.close();
  await browser.close();
  await page.goto(`/demo-sessions/${sessionId}/report`);
  await expect(page.getByTestId("report-participants")).toContainText("1 attendee");
  await expect(page.getByTestId("report-actions")).toContainText("Clicked");
  await expect(page.getByText("How long does a typical rollout take?").first()).toBeVisible();
  await page.getByRole("button", { name: "Add to the lead's timeline" }).click();
  await expect(page.getByTestId("crm-approved")).toBeVisible();

  // Minute 8-9: usage, provider modes and what is real vs simulated.
  await page.getByRole("link", { name: "Usage", exact: true }).click();
  await expect(page.getByTestId("usage-table")).toContainText("Demo session");
  await expect(page.getByTestId("usage-table")).toContainText("not invoice-reconciled");
  await page.getByRole("link", { name: "Status", exact: true }).click();
  const matrix = page.getByTestId("capability-matrix");
  await expect(matrix).toContainText("SIMULATED");
  await expect(matrix).toContainText("PLANNED");
  await expect(page.getByTestId("environment")).toContainText("Database: running");
  await page.getByRole("link", { name: "Analytics", exact: true }).click();
  await expect(page.getByTestId("metric-sessions_completed")).toContainText("1");
});
