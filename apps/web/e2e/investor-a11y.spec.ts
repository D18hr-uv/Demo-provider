import { execFileSync } from "node:child_process";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { resetAndSeed, signInFounder, TEST_DB } from "./seeded";

// P11-03: accessibility (axe, WCAG 2 A/AA: no serious or critical issue), phone width (390 px:
// no sideways scrolling, the main action visible) and keyboard-only use, on the seeded data.

async function axe(page: Page, name: string): Promise<string[]> {
  await page.waitForLoadState("networkidle");
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  return r.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${name}: ${v.id} (${v.nodes.length}) ${v.nodes[0]?.target.join(" ")}`);
}

async function noSidewaysScroll(page: Page) {
  const [scroll, client] = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    document.documentElement.clientWidth,
  ]);
  expect(scroll, `${page.url()} scrolls sideways`).toBeLessThanOrEqual(client + 1);
}

async function seededSession(page: Page) {
  const tenants = (await (await page.request.get("/api/v1/tenants")).json()).data as {
    id: string;
    name: string;
  }[];
  const tenantId = tenants.find((t) => t.name === "Northstar Flow")!.id;
  await page.getByLabel("Active tenant").selectOption(tenantId);
  const h = { "X-Tenant-ID": tenantId };
  const demos = (await (await page.request.get("/api/v1/demos", { headers: h })).json()).data;
  const demo = demos.find((d: { status: string }) => d.status === "published");
  const start = new Date(Date.now() + 60 * 60_000).toISOString();
  const r = await page.request.post(`/api/v1/demos/${demo.id}/sessions`, {
    headers: h,
    data: { start_at: start, timezone: "UTC" },
  });
  expect(r.ok(), await r.text()).toBeTruthy();
  const out = (await r.json()).data;
  const link = (
    await (await page.request.get(`/api/v1/demos/${demo.id}/booking-link`, { headers: h })).json()
  ).data;
  return {
    h,
    demoId: demo.id as string,
    sessionId: out.session.id as string,
    joinUrl: out.join_url as string,
    bookUrl: new URL(link.url, "http://x").pathname,
  };
}

test("main pages have no serious accessibility issues and work at phone width", async ({
  page,
  browser,
}) => {
  test.setTimeout(180_000);
  resetAndSeed();
  const issues: string[] = [];
  await page.goto("/login");
  issues.push(...(await axe(page, "login")));
  await signInFounder(page);
  const { h, sessionId, joinUrl, bookUrl, demoId } = await seededSession(page);
  const lead = (
    await (
      await page.request.get("/api/v1/leads?limit=1", {
        headers: { "X-Tenant-ID": await page.getByLabel("Active tenant").inputValue() },
      })
    ).json()
  ).data[0];

  const pages = [
    "/dashboard",
    "/business",
    "/knowledge",
    "/leads",
    "/pipeline",
    "/agents",
    "/conversations",
    "/demos",
    `/demos/${demoId}`,
    "/approvals",
    "/analytics",
    "/usage",
    "/status",
    `/demo-sessions/${sessionId}`,
  ];
  if (lead) pages.push(`/leads/${lead.id}`);
  for (const p of pages) {
    await page.goto(p);
    await expect(page.getByText("Resource not found.")).toHaveCount(0);
    issues.push(...(await axe(page, p)));
  }
  // Public pages, as a guest on a phone.
  const phone = await browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  });
  const g = await phone.newPage();
  await g.goto(bookUrl);
  await expect(g.getByRole("heading").first()).toBeVisible();
  issues.push(...(await axe(g, "booking")));
  await noSidewaysScroll(g);
  await g.goto(joinUrl);
  await expect(g.getByRole("button", { name: "Join the lobby" })).toBeVisible();
  issues.push(...(await axe(g, "join")));
  await noSidewaysScroll(g);
  // A finished session with its report.
  execFileSync("psql", [
    TEST_DB,
    "-c",
    `UPDATE demo_sessions SET status = 'completed', started_at = now() - interval '20 minutes', ` +
      `ended_at = now() WHERE id = '${sessionId}'`,
  ]);
  await page.goto(`/demo-sessions/${sessionId}/report`);
  await expect(page.getByTestId("report-participants")).toBeVisible();
  issues.push(...(await axe(page, "report")));

  const owner = await phone.newPage();
  await owner.context().addCookies(await page.context().cookies());
  await owner.goto("/dashboard");
  await owner.getByLabel("Active tenant").selectOption(h["X-Tenant-ID"]);
  await owner.goto(`/demo-sessions/${sessionId}/report`);
  await expect(owner.getByTestId("report-participants")).toBeVisible();
  await noSidewaysScroll(owner);
  for (const p of ["/dashboard", "/usage", "/analytics", "/status"]) {
    await owner.goto(p);
    await owner.waitForLoadState("networkidle");
    await noSidewaysScroll(owner);
  }
  await phone.close();

  expect(issues).toEqual([]);
});

test("a guest can join the lobby with the keyboard alone", async ({ page }) => {
  test.setTimeout(120_000);
  resetAndSeed();
  await signInFounder(page);
  const { joinUrl } = await seededSession(page);
  await page.context().clearCookies();
  await page.goto(joinUrl);
  const name = page.getByLabel("Your name (shown to the host)");
  await name.focus();
  await page.keyboard.type("Keyboard Guest");
  const reached: string[] = [];
  for (let i = 0; i < 12; i++) {
    await page.keyboard.press("Tab");
    const el = await page.evaluate(() => {
      const a = document.activeElement as HTMLElement | null;
      return a ? `${a.tagName}:${a.getAttribute("type") ?? ""}:${a.textContent?.trim() ?? ""}` : "";
    });
    reached.push(el);
    if (el.startsWith("INPUT:checkbox")) await page.keyboard.press("Space");
    if (el.includes("Join the lobby")) {
      await page.keyboard.press("Enter");
      break;
    }
  }
  expect(
    reached.some((r) => r.includes("Join the lobby")),
    reached.join(" | "),
  ).toBeTruthy();
  await expect(page.getByText(/lobby/i).first()).toBeVisible();
});

test("the accessibility check itself catches a real problem", async ({ page }) => {
  await page.setContent(
    '<main><h1>Form</h1><input type="text"><img src="x.png"><button></button></main>',
  );
  const found = await axe(page, "bad");
  expect(found.some((f) => f.includes("label") || f.includes("button-name"))).toBeTruthy();
});
