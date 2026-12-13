import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";

const MAILPIT = "http://localhost:8025";
const field = (scope: Page | Locator, label: string | RegExp) =>
  scope.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });

async function call(
  request: APIRequestContext,
  method: "post" | "put" | "patch",
  tenantId: string,
  path: string,
  data: unknown,
) {
  const r = await request[method](path, { headers: { "X-Tenant-ID": tenantId }, data });
  expect(r.ok(), `${path}: ${await r.text()}`).toBeTruthy();
  return (await r.json()).data;
}

async function setup(page: Page, id: string) {
  await page.goto("/register");
  await field(page, /^Your name/).fill("E2E Owner");
  await field(page, /^Email/).fill(`demo-${id}@example.test`);
  await field(page, /^Password/).fill("correct-horse-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await field(page, /^Workspace name/).fill(`Workspace ${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(page, "Active tenant")).toContainText(`Workspace ${id}`);
  const tenantId = (await (await page.request.get("/api/v1/tenants")).json()).data[0].id as string;
  const b = await call(page.request, "post", tenantId, "/api/v1/businesses", {
    display_name: `Northstar ${id}`,
    industry: "Software",
    country: "GB",
    timezone: "Europe/London",
  });
  const agent = await call(page.request, "post", tenantId, "/api/v1/agents", {
    name: "Maya",
    role: "demo_host",
    objective: "Host product demos",
    business_id: b.id,
  });
  await call(page.request, "patch", tenantId, `/api/v1/agents/${agent.id}`, { status: "active" });
  const week = Object.fromEntries(
    ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map((d) => [d, [["00:00", "24:00"]]]),
  );
  await call(page.request, "put", tenantId, "/api/v1/scheduling/availability", {
    timezone: "Europe/London",
    weekly: week,
    buffer_minutes: 0,
    min_notice_minutes: 120,
    booking_window_days: 14,
  });
  return { tenantId, business: b, agent };
}

async function publishedDemo(page: Page, id: string) {
  await page.goto("/demos");
  const form = page.getByRole("form", { name: "New demo" });
  await field(form, "Name").fill(`Tour ${id}`);
  await form.getByRole("button", { name: "Create demo" }).click();
  await expect(page.getByTestId("publish-state")).toHaveText("Draft · not published");
  await page.getByRole("combobox", { name: "Host agent" }).selectOption({ label: "Maya" });
  await field(page, /^Objective/).fill("Show approvals end to end");
  await expect(page.getByTestId("save-status")).toHaveText(/Saved · draft revision \d+/, {
    timeout: 10_000,
  });
  await expect(page.getByTestId("disclosure")).toContainText("Maya is an AI assistant");
  await field(page, "Preview question").fill("Do you integrate with SAP?");
  await page.getByRole("button", { name: "Preview", exact: true }).click();
  await expect(page.getByTestId("preview")).toContainText("PREVIEW");
  await expect(page.getByTestId("preview-answer")).toContainText("no approved evidence");
  await page.getByRole("button", { name: "Publish version 1" }).click();
  await expect(page.getByTestId("publish-state")).toHaveText("Published v1");
  return page.url().split("/").pop() as string;
}

test("publish a demo, book it from another browser, email in Mailpit, guest sees disclosure", async ({
  page,
  browser,
}) => {
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  await setup(page, id);
  await publishedDemo(page, id);

  await page.getByRole("button", { name: "Create booking link" }).click();
  const bookingUrl = await page.getByTestId("booking-link").getAttribute("href");
  expect(bookingUrl).toMatch(/^\/book\//);

  const guest = await browser.newContext({ timezoneId: "America/New_York" });
  const gp = await guest.newPage();
  await gp.goto(bookingUrl!);
  await expect(gp.getByTestId("ai-disclosure")).toContainText("AI assistant");
  await expect(gp.getByText("Times are shown in your timezone (America/New_York).")).toBeVisible();
  await expect(gp.getByRole("radio").first()).toHaveText(/^\d\d:\d\d E[SD]T$/);
  await gp.getByRole("radio").first().click();
  const email = `guest-${id}@visitor.example.com`;
  await field(gp, "Your name").fill("Ana Silva");
  await field(gp, /^Email/).fill(email);
  await gp.getByRole("button", { name: "Book this time" }).click();
  await expect(gp.getByRole("heading", { name: "You are booked" })).toBeVisible();
  await expect(gp.getByTestId("booked-time")).toContainText(/E[SD]T/);
  const joinPath = await gp.getByTestId("join-link").getAttribute("href");

  await expect
    .poll(
      async () => {
        const q = encodeURIComponent(`to:"${email}"`);
        return (await (await page.request.get(`${MAILPIT}/api/v1/search?query=${q}`)).json())
          .messages_count;
      },
      { timeout: 15_000 },
    )
    .toBe(1);

  await gp.goto(joinPath!);
  await expect(gp.getByTestId("ai-disclosure")).toContainText("Maya is an AI assistant");
  await expect(gp.getByTestId("recording-policy")).toHaveText(/not recorded/);
  await expect(gp.getByRole("heading", { name: "Change your booking" })).toBeVisible();
  await field(gp, "Your name (shown to the host)").fill("Ana");
  await gp.getByRole("checkbox").check();
  await gp.getByRole("button", { name: "Join the lobby" }).click();
  await expect(gp.getByText(/^The lobby opens \d+ minutes before the start/)).toBeVisible();

  await page.goto("/demo-sessions");
  await expect(page.getByRole("cell", { name: "Ana Silva" })).toBeVisible();
  await guest.close();
});

test("group session: guest joins the lobby from another browser; a revoked link is refused", async ({
  page,
  browser,
}) => {
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  const { tenantId } = await setup(page, id);
  const demoId = await publishedDemo(page, id);
  const start = new Date(Date.now() + 6 * 60_000).toISOString();
  const out = await call(page.request, "post", tenantId, `/api/v1/demos/${demoId}/sessions`, {
    start_at: start,
    timezone: "Europe/London",
    capacity: 5,
  });

  const guest = await browser.newContext();
  const gp = await guest.newPage();
  await gp.goto(out.join_url);
  await expect(gp.getByTestId("ai-disclosure")).toContainText("AI assistant");
  await expect(gp.getByTestId("privacy-notice")).toBeVisible();
  await field(gp, "Your name (shown to the host)").fill("Ravi");
  await gp.getByRole("checkbox").check();
  await gp.getByRole("button", { name: "Join the lobby" }).click();
  await expect(gp.getByTestId("lobby")).toBeVisible();
  await expect(gp.getByText(/Room: PLANNED/)).toBeVisible();

  await page.goto(`/demo-sessions/${out.session.id}`);
  await expect(page.getByText(/Ravi \(attendee\)/)).toBeVisible();
  await page.getByRole("button", { name: "Revoke" }).click();
  await expect(page.getByTestId("invite-state").first()).toHaveText("Revoked");

  const late = await browser.newContext();
  const lp = await late.newPage();
  await lp.goto(out.join_url);
  await expect(lp.getByTestId("join-error")).toContainText("not valid any more");
  await guest.close();
  await late.close();
});
