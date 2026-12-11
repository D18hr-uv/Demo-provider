import { expect, test, type Locator, type Page } from "@playwright/test";

/** Exact-label lookup limited to visible fields (Next.js keeps previous routes mounted). */
const field = (scope: Page | Locator, label: string | RegExp) =>
  scope.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });

const unique = () => `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;

async function ownerWithBusiness(page: Page, id: string) {
  await page.goto("/register");
  await field(page, /^Your name/).fill("E2E Owner");
  await field(page, /^Email/).fill(`agents-${id}@example.test`);
  await field(page, /^Password/).fill("correct-horse-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await field(page, /^Workspace name/).fill(`Workspace ${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(page, "Active tenant")).toContainText(`Workspace ${id}`);
  await page.goto("/business/new");
  await field(page, /^Company name/).fill(`Biz ${id}`);
  await field(page, /^Industry \/ category/).fill("Education");
  await field(page, /^Timezone/).fill("Asia/Kolkata");
  await page.getByRole("button", { name: "Save business" }).click();
  await expect(page.getByRole("heading", { name: `Biz ${id}` })).toBeVisible();
}

test("owner configures catalog, builds an agent, and policy follows grants", async ({ page }) => {
  const id = unique();
  await ownerWithBusiness(page, id);

  // Product with no price is shown as missing; adding a current price fixes it.
  const productForm = page.getByRole("form", { name: "Add product or service" });
  await field(productForm, /^Name/).fill("Data Course");
  await productForm.getByRole("button", { name: "Add product" }).click();
  await expect(page.getByTestId("price-Data Course")).toHaveText("Price missing");

  await page.getByText("Add a price for Data Course").click();
  const priceForm = page.getByRole("form", { name: "Add price Data Course" });
  await field(priceForm, /^Amount/).fill("45000");
  await field(priceForm, /^Unit/).fill("per learner");
  await field(priceForm, /^Currency/).fill("inr");
  await priceForm.getByRole("button", { name: "Save price" }).click();
  await expect(priceForm.getByText("three-letter uppercase currency")).toBeVisible();
  await field(priceForm, /^Currency/).fill("INR");
  await priceForm.getByRole("button", { name: "Save price" }).click();
  await expect(page.getByTestId("price-Data Course")).toHaveText(
    "Current: INR 45000.00 per learner",
  );

  // Approved claims need evidence.
  const claimForm = page.getByRole("form", { name: "Add claim" });
  await field(claimForm, /^Claim \*/).fill("Weekly mentoring included");
  await claimForm.getByRole("button", { name: "Add claim" }).click();
  await expect(claimForm.getByText("Approved claims need evidence.")).toBeVisible();
  await field(claimForm, /^Evidence/).fill("Syllabus 2026");
  await claimForm.getByRole("button", { name: "Add claim" }).click();
  await expect(page.getByText("Usable today")).toBeVisible();

  // Agent: created as a draft with no tools.
  await page.getByRole("link", { name: "Agents", exact: true }).click();
  await expect(page.getByText("No agents yet.")).toBeVisible();
  await page.getByRole("link", { name: "New agent" }).click();
  await field(page, /^Name/).fill("Owen");
  await field(page, "Role").selectOption("outreach");
  await field(page, /^Objective/).fill("Invite enquiries to a counselling call.");
  await page.getByRole("button", { name: "Create agent" }).click();
  await expect(page.getByRole("heading", { name: "Owen" })).toBeVisible();
  await expect(page.getByText(/version 1 ·/)).toBeVisible();

  await field(page, "Status").selectOption("active");
  await page.getByRole("button", { name: "Save agent" }).click();
  await expect(page.getByText(/version 2 ·/)).toBeVisible();

  await page.getByRole("checkbox", { name: /knowledge\.search/ }).check();
  await page.getByRole("button", { name: "Save tools" }).click();
  await expect(page.getByText(/version 3 ·/)).toBeVisible();

  // email.send not granted → denied.
  await field(page, "Tool").selectOption("email.send");
  await page.getByRole("button", { name: "Check policy" }).click();
  await expect(page.getByTestId("policy-result")).toContainText("Denied");
  await expect(page.getByTestId("policy-result")).toContainText("TOOL_NOT_GRANTED");

  // Granted, but Assistant preset → needs a human.
  await page.getByRole("checkbox", { name: /email\.send/ }).check();
  await page.getByRole("button", { name: "Save tools" }).click();
  await expect(page.getByText(/version 4 ·/)).toBeVisible();
  await field(page, "Tool").selectOption("email.send");
  await page.getByRole("button", { name: "Check policy" }).click();
  await expect(page.getByTestId("policy-result")).toContainText("Needs human approval");
  await expect(page.getByTestId("policy-result")).toContainText("APPROVAL_REQUIRED");

  await expect(page.getByTestId("versions").locator("li")).toHaveCount(4);
  await page.reload();
  await expect(page.getByRole("checkbox", { name: /email\.send/ })).toBeChecked();
});
