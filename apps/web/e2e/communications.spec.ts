import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";

const MAILPIT = "http://localhost:8025";
const field = (scope: Page | Locator, label: string | RegExp) =>
  scope.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });

async function api(request: APIRequestContext, tenantId: string, path: string, data: unknown) {
  const r = await request.post(path, { headers: { "X-Tenant-ID": tenantId }, data });
  expect(r.ok(), `${path}: ${await r.text()}`).toBeTruthy();
  return (await r.json()).data;
}

async function signUp(page: Page, id: string): Promise<string> {
  await page.goto("/register");
  await field(page, /^Your name/).fill("E2E Owner");
  await field(page, /^Email/).fill(`comms-${id}@example.test`);
  await field(page, /^Password/).fill("correct-horse-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await field(page, /^Workspace name/).fill(`Workspace ${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(page, "Active tenant")).toContainText(`Workspace ${id}`);
  const tenants = await (await page.request.get("/api/v1/tenants")).json();
  return tenants.data[0].id as string;
}

async function business(page: Page, tenantId: string, id: string) {
  return api(page.request, tenantId, "/api/v1/businesses", {
    display_name: `Northstar ${id}`,
    industry: "Software",
    country: "IN",
    timezone: "Asia/Kolkata",
  });
}

test("email reaches Mailpit, a reply updates the thread and timeline, STOP blocks sends", async ({
  page,
}) => {
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  const tenantId = await signUp(page, id);
  const b = await business(page, tenantId, id);
  const lead = await api(page.request, tenantId, "/api/v1/leads", {
    full_name: "Aarav Mehta",
    email: `aarav-${id}@kestrel.example`,
    company_name: "Kestrel Logistics",
    business_id: b.id,
  });

  await page.goto(`/leads/${lead.id}`);
  await page.getByRole("button", { name: "Email", exact: true }).click();
  await expect(page.getByTestId("provider-mode").first()).toHaveText("LOCAL — Mailpit test inbox");
  const subject = `Approvals for Kestrel ${id}`;
  await expect(field(page, "Message")).toHaveValue(/^Hi Aarav,/);
  await field(page, "Subject").fill(subject);
  await field(page, "Message").fill("Hi Aarav,\n\nCould approvals be simpler for your team?");
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.getByTestId("message-preview")).toContainText("Reply STOP to opt out");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByTestId("message-status").first()).toHaveText("Delivered to local inbox", {
    timeout: 15_000,
  });

  const q = encodeURIComponent(`subject:"${subject}"`);
  const found = await (await page.request.get(`${MAILPIT}/api/v1/search?query=${q}`)).json();
  expect(found.messages).toHaveLength(1);
  expect(found.messages[0].To[0].Address).toBe(`aarav-${id}@kestrel.example`);

  const reply = page.getByRole("form", { name: "Simulate reply" });
  await field(reply, "Reply text").fill("Sounds good, tell me more");
  await reply.getByRole("button", { name: "Receive reply" }).click();
  const thread = page.getByTestId("thread");
  await expect(thread).toContainText("Prospect");
  await expect(thread).toContainText("Interested");

  await page.getByRole("link", { name: "Open lead" }).click();
  await expect(page.getByText(/Reply received \(interested\)/)).toBeVisible();
  await page.getByRole("link", { name: "Email", exact: true }).click();

  await field(reply, "Reply text").fill("STOP");
  await reply.getByRole("button", { name: "Receive reply" }).click();
  await expect(page.getByTestId("opted-out")).toBeVisible();
  const blocked = await page.request.post(
    `/api/v1/conversations/${page.url().split("/").pop()}/messages`,
    { headers: { "X-Tenant-ID": tenantId }, data: { subject: "Again", body: "Hello?" } },
  );
  expect(blocked.status()).toBe(422);
  await page.getByRole("link", { name: "Open lead" }).click();
  await expect(page.getByTestId("lead-opted-out")).toBeVisible();
});

test("website chat discloses AI, abstains without knowledge, and hands over to a person", async ({
  page,
}) => {
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  const tenantId = await signUp(page, id);
  const b = await business(page, tenantId, id);
  await page.goto(`/business/${b.id}`);
  await page.getByRole("button", { name: "Turn on website chat" }).click();
  const href = await page.getByTestId("widget-link").getAttribute("href");
  expect(href).toMatch(/^\/chat\//);

  await page.goto(href!);
  await expect(page.getByTestId("ai-disclosure")).toHaveText(
    "You are chatting with an AI assistant, not a person.",
  );
  await expect(page.getByTestId("privacy-notice")).toContainText("30 days");
  await page.getByRole("button", { name: "Start chat" }).click();
  await field(page, "Your message").fill("Do you sell bicycles?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  const chat = page.getByTestId("chat-messages");
  await expect(chat).toContainText("I don't have approved information on that.");
  await page.getByRole("button", { name: "Talk to a person" }).click();
  await field(page, "Your name").fill("Meera");
  await page.getByRole("button", { name: "Ask for a person" }).click();
  await expect(page.getByText("A person has been asked to reply.")).toBeVisible();

  await page.goto("/conversations");
  await field(page, "Filter conversations").selectOption("needs_human");
  await expect(page.getByRole("link", { name: "Meera" })).toBeVisible();
});
