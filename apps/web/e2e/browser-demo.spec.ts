import { execFileSync } from "node:child_process";
import { chromium, expect, test, type Locator, type Page } from "@playwright/test";

// P10: the AI host drives the local sample product (:8310) and guests see each action as a
// captioned screenshot; after the demo the owner reviews the report and sends it to the CRM.
const SANDBOX = "http://127.0.0.1:8310";
const TEST_DB = "postgresql://aisw:aisw_local_only@localhost:5432/aisw_test";
const field = (scope: Page | Locator, label: string | RegExp) =>
  scope.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });

async function setup(page: Page, id: string) {
  await page.goto("/register");
  await field(page, /^Your name/).fill("E2E Owner");
  await field(page, /^Email/).fill(`browser-${id}@example.test`);
  await field(page, /^Password/).fill("correct-horse-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await field(page, /^Workspace name/).fill(`Workspace ${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(page, "Active tenant")).toContainText(`Workspace ${id}`);
  const tenantId = (await (await page.request.get("/api/v1/tenants")).json()).data[0].id as string;
  const h = { "X-Tenant-ID": tenantId };
  const send = async (method: "post" | "put" | "patch", path: string, data: unknown) => {
    const r = await page.request[method](path, { headers: h, data });
    expect(r.ok(), `${path}: ${await r.text()}`).toBeTruthy();
    return (await r.json()).data;
  };
  const b = await send("post", "/api/v1/businesses", {
    display_name: `Northstar ${id}`,
    industry: "Software",
    country: "GB",
    timezone: "Europe/London",
  });
  const leadEmail = `aarav-${id}@kestrel.example`;
  const lead = await send("post", "/api/v1/leads", {
    business_id: b.id,
    full_name: "Aarav Mehta",
    email: leadEmail,
    company_name: "Kestrel Logistics",
    country: "GB",
  });
  const agent = await send("post", "/api/v1/agents", {
    name: "Maya",
    role: "demo_host",
    objective: "Host product demos",
    business_id: b.id,
  });
  await send("patch", `/api/v1/agents/${agent.id}`, { status: "active" });
  const demo = await send("post", "/api/v1/demos", {
    business_id: b.id,
    name: `Approvals tour ${id}`,
    demo_type: "software",
    duration_minutes: 30,
    host_agent_id: agent.id,
  });
  await send("put", `/api/v1/demos/${demo.id}/steps`, {
    steps: [
      { kind: "welcome", title: "Welcome", config: {} },
      {
        kind: "section",
        title: "Approve a request",
        config: {
          text: "Requests wait in one queue.",
          actions: [
            { type: "open", url: `${SANDBOX}/approvals`, label: "Approvals" },
            { type: "click", target: "[data-demo=open-AP-1001]", label: "AP-1001" },
            { type: "click", target: "[data-demo=approve]", label: "Approve" },
            { type: "inspect", target: "[data-demo=status]", label: "the status" },
          ],
        },
      },
      { kind: "closing", title: "Thanks", config: {} },
    ],
  });
  await send("post", `/api/v1/demos/${demo.id}/publish`, {});
  await send("put", "/api/v1/scheduling/availability", {
    timezone: "Europe/London",
    weekly: Object.fromEntries(
      ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map((d) => [d, [["00:00", "24:00"]]]),
    ),
    buffer_minutes: 0,
    min_notice_minutes: 10,
    booking_window_days: 14,
  });
  const link = await send("post", `/api/v1/demos/${demo.id}/booking-link`, {});
  const key = (link.url as string).split("/").pop()!;
  const slots = (await (await page.request.get(`/api/v1/public/book/${key}`)).json()).data.slots;
  const booked = await page.request.post(`/api/v1/public/book/${key}`, {
    headers: { "Idempotency-Key": `e2e-${id}` },
    data: {
      start_at: slots[0].start_at,
      name: "Aarav Mehta",
      email: leadEmail,
      timezone: "Europe/London",
    },
  });
  expect(booked.ok(), await booked.text()).toBeTruthy();
  const out = (await booked.json()).data;
  const list = (await (await page.request.get("/api/v1/demo-sessions", { headers: h })).json())
    .data;
  const sessionId = list[0].id as string;
  // The booked slot can be up to 30 minutes away: start it now so the test need not wait.
  execFileSync("psql", [
    TEST_DB,
    "-c",
    `UPDATE demo_sessions SET start_at = now() + interval '15 seconds', ` +
      `end_at = now() + interval '31 minutes' WHERE id = '${sessionId}'`,
  ]);
  return { h, joinUrl: out.join_url as string, sessionId, leadId: lead.id as string };
}

test("the AI host demos the sample product; the owner approves the report into the CRM", async ({
  page,
  baseURL,
}) => {
  test.setTimeout(180_000);
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  const { h, joinUrl, sessionId, leadId } = await setup(page, id);

  const browser = await chromium.launch({
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
  });
  const ctx = await browser.newContext({ baseURL, permissions: ["camera", "microphone"] });
  const g = await ctx.newPage();
  await g.goto(joinUrl);
  await field(g, "Your name (shown to the host)").fill("Aarav");
  await g.getByRole("checkbox").check();
  await g.getByRole("button", { name: "Join the lobby" }).click();
  await g.getByRole("button", { name: "Go to the room" }).click({ timeout: 30_000 });
  await g.getByRole("button", { name: "Enter the room" }).click();
  await expect(g.getByTestId("room")).toBeVisible({ timeout: 15_000 });

  // Each action replaces the stage with its screenshot and caption.
  const caption = g.getByTestId("browser-caption");
  const seen = new Set<string>();
  await expect
    .poll(
      async () => {
        const t = (await caption.count()) ? await caption.textContent() : null;
        if (t) seen.add(t);
        return seen.size;
      },
      { timeout: 90_000, intervals: [100] },
    )
    .toBeGreaterThanOrEqual(3);
  expect([...seen].some((t) => t.startsWith("Maya clicked"))).toBeTruthy();
  await expect(g.getByRole("img", { name: /Screen of the product/ })).toBeVisible();

  await field(g, "Your question").fill("How much does it cost?");
  await g.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(g.locator('[data-kind="answer"]').first()).toBeVisible({ timeout: 15_000 });

  const ended = await page.request.post(`/api/v1/demo-sessions/${sessionId}/end`, {
    headers: h,
    data: {},
  });
  expect(ended.ok(), await ended.text()).toBeTruthy();
  await browser.close();

  await page.goto(`/demo-sessions/${sessionId}`);
  await page.getByRole("link", { name: "Open report" }).click();
  await expect(page.getByTestId("report-participants")).toContainText("1 attendee");
  await expect(page.getByTestId("report-actions")).toContainText("Clicked Approve");
  await expect(page.getByText("How much does it cost?").first()).toBeVisible();
  await expect(page.getByRole("cell", { name: "LOCAL" }).first()).toBeVisible();

  await page.getByLabel("Outcome").selectOption("interested");
  await page.getByRole("button", { name: "Save correction" }).click();
  await expect(page.getByTestId("report-outcome")).toHaveText("Interested (corrected)");
  await page.getByRole("button", { name: "Add to the lead's timeline" }).click();
  await expect(page.getByTestId("crm-approved")).toBeVisible();

  await page.goto(`/leads/${leadId}`);
  await expect(page.getByTestId("timeline")).toContainText("Joined the demo");
  await expect(page.getByTestId("lead-tasks")).toContainText("Follow up on the");
});
