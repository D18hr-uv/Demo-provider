import { expect, test, type Locator, type Page } from "@playwright/test";

const field = (scope: Page | Locator, label: string | RegExp) =>
  scope.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });

test("set an ICP, research and qualify a lead, read the reasons, override with a reason", async ({
  page,
}) => {
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  await page.goto("/register");
  await field(page, /^Your name/).fill("E2E Owner");
  await field(page, /^Email/).fill(`qual-${id}@example.test`);
  await field(page, /^Password/).fill("correct-horse-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await field(page, /^Workspace name/).fill(`Workspace ${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(page, "Active tenant")).toContainText(`Workspace ${id}`);

  // business + ICP
  await page.getByRole("link", { name: "Business", exact: true }).click();
  await page.getByRole("link", { name: "New business" }).click();
  await field(page, /^Company name/).fill(`Biz ${id}`);
  await field(page, /^Industry \/ category/).fill("Software (SaaS)");
  await page.getByRole("button", { name: "Save business" }).click();
  await expect(page.getByRole("heading", { name: `Biz ${id}` })).toBeVisible();
  await page.getByRole("link", { name: "Ideal customer profile" }).click();
  const icp = page.getByRole("form", { name: "Ideal customer profile" });
  await field(icp, "Target industries").fill("Logistics, Healthcare");
  await field(icp, "Target countries (2-letter codes)").fill("IN");
  await field(icp, "Smallest company (employees)").fill("50");
  await field(icp, "Largest company (employees)").fill("500");
  await field(icp, "Decision-maker job titles").fill("head of operations, COO");
  await field(icp, "Need keywords").fill("approval, workflow");
  await field(icp, "Data confidence").fill("10");
  await expect(icp.getByText("Total 105 of 100")).toBeVisible();
  await expect(icp.getByRole("button", { name: "Save new version" })).toBeDisabled();
  await field(icp, "Data confidence").fill("5");
  await icp.getByRole("button", { name: "Save new version" }).click();
  await expect(page.getByText("Saved as version 1.")).toBeVisible();
  await expect(page.getByText("Version 1 active")).toBeVisible();

  // lead with a company that has prepared (SIMULATED) evidence
  await page.getByRole("link", { name: "Leads", exact: true }).click();
  await page.getByRole("button", { name: "Add a lead" }).click();
  const add = page.getByRole("form", { name: "Add a lead" });
  await field(add, /^Name/).fill("Aarav Mehta");
  await field(add, "Email").fill(`aarav-${id}@kestrel-logistics.example`);
  await field(add, "Job title").fill("Head of Operations");
  await field(add, "Company").fill("Kestrel Logistics");
  await field(add, "Company website").fill("kestrel-logistics.example");
  await field(add, "Country code").fill("IN");
  await add.getByRole("button", { name: /add lead|save/i }).click();
  await page.getByRole("link", { name: "Aarav Mehta" }).click();

  await expect(page.getByText(/Not scored yet/)).toBeVisible();
  await page.getByRole("button", { name: "Run research" }).click();
  await expect(page.getByTestId("research-run")).toContainText("Completed");
  const facts = page.getByTestId("research-facts");
  await expect(facts).toContainText("SIMULATED");
  await expect(facts).toContainText("240 employees");
  await expect(facts).toContainText("Lead record, added manually");

  await page.getByRole("button", { name: "Qualify" }).click();
  await expect(page.getByTestId("score-headline")).toContainText(
    /Score \d+\/100 · Confidence 0\.\d\d · Rule version 1/,
  );
  await expect(page.getByTestId("score-result")).toHaveText("Qualified");
  const criteria = page.getByTestId("score-criteria");
  await expect(criteria).toContainText("Decision-maker relevance");
  await expect(criteria).toContainText("“Head of Operations” matches “head of operations”.");
  await expect(criteria).toContainText(/dated \d/);
  await expect(page.getByTestId("lead-stage")).toHaveText("Qualified");

  // reject the job title: re-scoring shows it as missing, not as a negative
  await page.getByRole("button", { name: "Reject Job title" }).click();
  await page.getByRole("button", { name: "Re-score" }).click();
  await expect(criteria).toContainText("No evidence yet (not counted against)");
  await expect(page.getByTestId("score-missing")).toContainText("not counted against this lead");

  // override with a reason
  const override = page.getByRole("form", { name: "Override qualification" });
  await field(override, "New result").selectOption({ label: "Not qualified" });
  await field(override, "Reason (at least 10 characters)").fill(
    "Called them: no budget until 2028.",
  );
  await override.getByRole("button", { name: "Record override" }).click();
  await expect(page.getByTestId("score-result")).toHaveText("Not qualified");
  await expect(page.getByTestId("score-override")).toContainText("no budget until 2028");
  await expect(page.getByTestId("timeline")).toContainText("Qualification overridden");

  // the list shows the effective result
  await page.getByRole("link", { name: "Leads", exact: true }).click();
  await expect(page.getByRole("row", { name: /Aarav Mehta/ })).toContainText("Not qualified");
});
