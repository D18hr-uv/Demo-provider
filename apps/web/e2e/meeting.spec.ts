import { execFileSync } from "node:child_process";
import { chromium, expect, test, type Locator, type Page } from "@playwright/test";

// Two guests and the AI host in a real (local LiveKit) room; a co-host takes over and hands back.
const field = (scope: Page | Locator, label: string | RegExp) =>
  scope.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });

const FAQ =
  "Pricing\n\nThe Starter plan costs 49 euros per month and includes five seats.\n\n" +
  "Support\n\nSupport is available by email on weekdays from 9 to 5.";

async function owner(page: Page, id: string) {
  await page.goto("/register");
  await field(page, /^Your name/).fill("E2E Owner");
  await field(page, /^Email/).fill(`room-${id}@example.test`);
  await field(page, /^Password/).fill("correct-horse-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await field(page, /^Workspace name/).fill(`Workspace ${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(page, "Active tenant")).toContainText(`Workspace ${id}`);
  const tenantId = (await (await page.request.get("/api/v1/tenants")).json()).data[0].id as string;
  const h = { "X-Tenant-ID": tenantId };
  const post = async (path: string, data: unknown) => {
    const r = await page.request.post(path, { headers: h, data });
    expect(r.ok(), `${path}: ${await r.text()}`).toBeTruthy();
    return (await r.json()).data;
  };
  const b = await post("/api/v1/businesses", {
    display_name: `Northstar ${id}`,
    industry: "Software",
    country: "GB",
    timezone: "Europe/London",
  });
  const agent = await post("/api/v1/agents", {
    name: "Maya",
    role: "demo_host",
    objective: "Host product demos",
    business_id: b.id,
  });
  const r = await page.request.patch(`/api/v1/agents/${agent.id}`, {
    headers: h,
    data: { status: "active" },
  });
  expect(r.ok()).toBeTruthy();
  const up = await page.request.post("/api/v1/knowledge/sources", {
    headers: h,
    multipart: {
      title: "FAQ",
      rights_basis: "owned",
      business_id: b.id,
      file: { name: "faq.txt", mimeType: "text/plain", buffer: Buffer.from(FAQ) },
    },
  });
  expect(up.ok(), await up.text()).toBeTruthy();
  const src = (await up.json()).data;
  await expect
    .poll(
      async () =>
        (
          await (
            await page.request.get(`/api/v1/knowledge/sources/${src.id}`, { headers: h })
          ).json()
        ).data.status,
      { timeout: 20_000 },
    )
    .toBe("ready");
  await post(`/api/v1/knowledge/sources/${src.id}/approve`, {});
  const demo = await post("/api/v1/demos", {
    business_id: b.id,
    name: `Room tour ${id}`,
    demo_type: "software",
    duration_minutes: 30,
    host_agent_id: agent.id,
    knowledge_source_ids: [src.id],
  });
  await post(`/api/v1/demos/${demo.id}/publish`, {});
  const out = await post(`/api/v1/demos/${demo.id}/sessions`, {
    start_at: new Date(Date.now() + 6 * 60_000).toISOString(),
    timezone: "Europe/London",
    capacity: 5,
  });
  return { joinUrl: out.join_url as string, sessionId: out.session.id as string };
}

// Each guest gets its own browser process, like a real guest: two contexts in one
// browser share its media service, which stalls a page for seconds per remote track.
async function guest(baseURL: string, joinUrl: string, name: string) {
  const browser = await chromium.launch({
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
  });
  const ctx = await browser.newContext({ baseURL, permissions: ["camera", "microphone"] });
  const page = await ctx.newPage();
  await page.goto(joinUrl);
  await field(page, "Your name (shown to the host)").fill(name);
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Join the lobby" }).click();
  await page.getByRole("button", { name: "Go to the room" }).click({ timeout: 20_000 });
  await page.getByRole("button", { name: "Enter the room" }).click();
  await expect(page.getByTestId("room")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("provider-label")).toHaveText("LOCAL — LiveKit on this computer");
  await expect(page.getByTestId("connection")).toHaveText("Connected", { timeout: 15_000 });
  return { browser, page };
}

test("two guests and the AI host share a room; a co-host takes over and hands back", async ({
  page,
  baseURL,
}) => {
  test.setTimeout(120_000);
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  const { joinUrl, sessionId } = await owner(page, id);

  const ana = await guest(baseURL!, joinUrl, "Ana");
  const ben = await guest(baseURL!, joinUrl, "Ben");
  for (const g of [ana, ben]) {
    await expect(g.page.getByTestId("room-disclosure")).toContainText("Maya is an AI assistant");
    await expect(g.page.getByTestId("ai-tile")).toBeVisible({ timeout: 20_000 });
    await expect(g.page.locator('[data-kind="disclosure"]').first()).toContainText(
      "is an AI assistant",
      { timeout: 20_000 },
    );
  }

  await field(ana.page, "Your question").fill("How much does the Starter plan cost?");
  await ana.page.getByRole("button", { name: "Ask", exact: true }).click();
  for (const g of [ana, ben]) {
    const answer = g.page.locator('[data-kind="answer"]').first();
    await expect(answer).toContainText("49", { timeout: 15_000 });
    await expect(answer).toContainText("Source: FAQ");
  }

  // Observer: watch only.
  await page.goto(`/demo-sessions/${sessionId}/room?role=observer`);
  await page.getByRole("button", { name: "Enter the room" }).click();
  await expect(page.getByTestId("room")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: "Take over from the AI" })).toHaveCount(0);
  await expect(page.getByLabel("Your question")).toHaveCount(0);
  await page.getByRole("button", { name: "Leave" }).click();

  // Co-host takes over with confirmation.
  await page.goto(`/demo-sessions/${sessionId}/room?role=cohost`);
  await page.getByRole("button", { name: "Enter the room" }).click();
  await page.getByRole("button", { name: "Take over from the AI" }).click({ timeout: 15_000 });
  await expect(page.getByRole("alertdialog")).toContainText("AI host will stop");
  await page.getByRole("button", { name: "Yes, take over" }).click();
  await expect(page.getByText("You are presenting. The AI host is paused.")).toBeVisible();
  await expect(ana.page.getByTestId("controller")).toHaveText(
    "A person from the team is presenting",
    { timeout: 10_000 },
  );

  // While a person presents, guests' questions go to them, not to the AI.
  await field(ben.page, "Your question").fill("When is support available?");
  await ben.page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.locator('[data-kind="guest-question"]')).toContainText(
    "When is support available?",
    { timeout: 10_000 },
  );

  await page.getByRole("button", { name: "Hand back to the AI" }).click({ timeout: 10_000 });
  await expect(ana.page.getByTestId("controller")).toHaveText("The AI host is presenting", {
    timeout: 10_000,
  });
  await field(ana.page, "Your question").fill("Is support available on weekdays?");
  await ana.page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(ben.page.locator('[data-kind="answer"]')).toHaveCount(2, { timeout: 15_000 });
  await expect(ben.page.locator('[data-kind="answer"]').nth(1)).toContainText("weekdays");
  // The presenter's question was not answered again by the AI after the hand-back.
  await expect(ben.page.locator('[data-kind="answer"]').nth(1)).toContainText(
    "Is support available on weekdays?",
  );

  await ana.browser.close();
  await ben.browser.close();
});

test("when the AI host cannot join, guests get the presentation instead", async ({
  page,
  baseURL,
}) => {
  test.setTimeout(90_000);
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  const { joinUrl, sessionId } = await owner(page, id);
  // The host worker gave up on this session (what it does after its bounded retries).
  execFileSync("psql", [
    "postgresql://aisw:aisw_local_only@localhost:5432/aisw_test",
    "-c",
    `UPDATE demo_sessions SET host_state = 'fallback', host_worker_id = NULL WHERE id = '${sessionId}'`,
  ]);
  const browser = await chromium.launch();
  const g = await (await browser.newContext({ baseURL })).newPage();
  await g.goto(joinUrl);
  await field(g, "Your name (shown to the host)").fill("Cara");
  await g.getByRole("checkbox").check();
  await g.getByRole("button", { name: "Join the lobby" }).click();
  await g.getByRole("button", { name: "Go to the room" }).click({ timeout: 20_000 });
  await g.getByRole("button", { name: "Enter the room" }).click();
  const deck = g.getByTestId("static-presentation");
  await expect(deck).toBeVisible({ timeout: 10_000 });
  await expect(deck).toContainText("The AI host could not join");
  await browser.close();
});
