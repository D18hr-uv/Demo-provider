import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";

const field = (scope: Page | Locator, label: string | RegExp) =>
  scope.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });

async function api(
  request: APIRequestContext,
  tenantId: string,
  method: "post" | "put" | "patch",
  path: string,
  data: unknown,
) {
  const r = await request[method](path, { headers: { "X-Tenant-ID": tenantId }, data });
  expect(r.ok(), `${method} ${path}: ${await r.text()}`).toBeTruthy();
  return (await r.json()).data;
}

async function signUp(page: Page, id: string): Promise<string> {
  await page.goto("/register");
  await field(page, /^Your name/).fill("E2E Owner");
  await field(page, /^Email/).fill(`agents-${id}@example.test`);
  await field(page, /^Password/).fill("correct-horse-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await field(page, /^Workspace name/).fill(`Workspace ${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(page, "Active tenant")).toContainText(`Workspace ${id}`);
  const tenants = await (await page.request.get("/api/v1/tenants")).json();
  return tenants.data[0].id as string;
}

test("run an outreach agent, edit and approve its email, see it queued once for Mailpit", async ({
  page,
}) => {
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  const tenantId = await signUp(page, id);
  const business = await api(page.request, tenantId, "post", "/api/v1/businesses", {
    display_name: `Biz ${id}`,
    industry: "Software",
    country: "IN",
    timezone: "Asia/Kolkata",
  });
  await api(page.request, tenantId, "post", "/api/v1/leads", {
    full_name: "Aarav Mehta",
    email: `aarav-${id}@kestrel.example`,
    company_name: "Kestrel Logistics",
    business_id: business.id,
  });
  const agent = await api(page.request, tenantId, "post", "/api/v1/agents", {
    name: "Owen — Outreach",
    role: "outreach",
    objective: "Invite operations leaders to a demo",
    business_id: business.id,
    autonomy_preset: "supervised",
  });
  await api(page.request, tenantId, "put", `/api/v1/agents/${agent.id}/grants`, {
    grants: [
      { tool_name: "lead.read" },
      { tool_name: "knowledge.search" },
      { tool_name: "email.send" },
    ],
  });
  await api(page.request, tenantId, "patch", `/api/v1/agents/${agent.id}`, { status: "active" });

  await page.goto(`/agents/${agent.id}`);
  const runForm = page.getByRole("form", { name: "Run agent" });
  await expect(field(runForm, "Lead")).toContainText("Aarav Mehta");
  await runForm.getByRole("button", { name: "Run agent" }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Waiting for approval", {
    timeout: 15_000,
  });
  await expect(page.getByRole("heading", { name: /Send email to aarav-/ })).toBeVisible();

  await page.getByRole("link", { name: "Approvals", exact: true }).click();
  const card = page.getByTestId("approval-card");
  await expect(card).toHaveCount(1);
  await expect(card).toContainText("LOCAL");
  await expect(card).toContainText("needs a person's approval");
  // The dev server can reload every open page when another test compiles a new route, which
  // resets the card mid-edit; retry the edit until the new version is shown (never twice).
  const subject = `A quick idea for Kestrel ${id}`;
  await expect(async () => {
    if (!((await page.getByTestId("approval-preview").textContent()) ?? "").includes(subject)) {
      await card.getByRole("button", { name: "Edit and resubmit" }).click({ timeout: 5_000 });
      await field(card, "Subject").fill(subject, { timeout: 5_000 });
      await card.getByRole("button", { name: "Resubmit for approval" }).click({ timeout: 5_000 });
    }
    await expect(page.getByTestId("approval-preview")).toContainText(subject, { timeout: 5_000 });
  }).toPass({ timeout: 45_000 });
  await page.getByTestId("approval-card").getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Nothing is waiting for approval.")).toBeVisible();

  await page.goto(`/agents/${agent.id}`);
  await page.getByTestId("agent-runs").getByRole("link", { name: "Aarav Mehta" }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Completed", { timeout: 15_000 });
  const steps = page.getByTestId("run-steps");
  await expect(steps).toContainText("LOCAL");
  await expect(steps).toContainText("Policy: needs approval");
  await expect(steps.getByText(/queued for the local Mailpit inbox/)).toHaveCount(1);
});

test("emergency stop shows a banner on every page and can be lifted", async ({ page }) => {
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  await signUp(page, id);
  await page.getByRole("link", { name: "Agents", exact: true }).click();
  await page.getByRole("button", { name: "Emergency stop" }).click();
  await field(page, "Reason").fill("Checking an incident");
  await page.getByRole("button", { name: "Stop all agents" }).click();
  const banner = page.getByTestId("emergency-banner");
  await expect(banner).toContainText("Emergency stop is on");
  await page.getByRole("link", { name: "Leads", exact: true }).click();
  await expect(banner).toBeVisible();
  await banner.getByRole("button", { name: "Turn off emergency stop" }).click();
  await expect(banner).toBeHidden();
});
