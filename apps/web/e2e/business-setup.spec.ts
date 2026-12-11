import { expect, test, type Page } from "@playwright/test";

/** Label lookup limited to visible fields (Next.js keeps previous routes mounted but hidden). */
const field = (page: Page, label: string | RegExp) =>
  page.getByLabel(label).filter({ visible: true });

const unique = () => `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;

async function register(page: Page, email: string) {
  await page.goto("/register");
  await field(page, "Your name").fill("E2E Owner");
  await field(page, "Email").fill(email);
  await field(page, "Password").fill("correct-horse-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

test("owner registers, creates a workspace and a business, and it persists", async ({ page }) => {
  const id = unique();
  await register(page, `owner-${id}@example.test`);

  await field(page, "Workspace name").fill(`Workspace ${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(page, "Active tenant")).toContainText(`Workspace ${id}`);

  await page.getByRole("link", { name: "Business", exact: true }).click();
  await expect(page.getByText("No business profile yet.")).toBeVisible();
  await page.getByRole("link", { name: "New business" }).click();

  await field(page, "Company name").fill(`Biz ${id}`);
  await field(page, "Industry / category").fill("Software (SaaS)");
  await field(page, /^Timezone/).fill("Mars/Base");
  await page.getByRole("button", { name: "Save business" }).click();
  await expect(page.getByText("Choose a valid timezone")).toBeVisible();

  await field(page, /^Timezone/).fill("Asia/Kolkata");
  await page.getByRole("button", { name: "Save business" }).click();
  await expect(page.getByRole("heading", { name: `Biz ${id}` })).toBeVisible();
  await expect(page.getByText("version 1")).toBeVisible();

  await page
    .getByLabel("Description", { exact: true })
    .filter({ visible: true })
    .fill("Edited in E2E");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("version 2")).toBeVisible();

  await page.reload();
  await expect(
    page.getByLabel("Description", { exact: true }).filter({ visible: true }),
  ).toHaveValue("Edited in E2E");
  await page.goto("/business");
  await expect(page.getByRole("link", { name: `Biz ${id}` })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/business");
  await expect(page).toHaveURL(/\/login$/);
});

test("another user cannot see or open the first user's business", async ({ browser }) => {
  const id = unique();
  const a = await (await browser.newContext()).newPage();
  await register(a, `a-${id}@example.test`);
  await field(a, "Workspace name").fill(`Private ${id}`);
  await a.getByRole("button", { name: "Create workspace" }).click();
  await a.goto("/business/new");
  await field(a, "Company name").fill(`Secret ${id}`);
  await field(a, "Industry / category").fill("Education");
  await a.getByRole("button", { name: "Save business" }).click();
  await expect(a.getByRole("heading", { name: `Secret ${id}` })).toBeVisible();
  const businessUrl = new URL(a.url()).pathname;

  const b = await (await browser.newContext()).newPage();
  await register(b, `b-${id}@example.test`);
  await field(b, "Workspace name").fill(`Other ${id}`);
  await b.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(b, "Active tenant")).not.toContainText(`Private ${id}`);
  await b.goto(businessUrl);
  await expect(b.getByText("This business was not found in the current workspace.")).toBeVisible();
  await expect(b.getByText(`Secret ${id}`)).toHaveCount(0);
});
