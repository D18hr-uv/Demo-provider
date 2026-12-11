import { expect, test, type Locator, type Page } from "@playwright/test";

const field = (scope: Page | Locator, label: string | RegExp) =>
  scope.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });

const CSV = [
  "Name,Email,Phone,Company,Website",
  "Asha Rao,asha@example.test,,Acme,acme.example",
  "Asha Rao,asha.r@personal.example,,Acme,",
  "Ravi Kumar,RAVI@example.test,,Beta,",
  "Ravi K, ravi@example.test ,,,",
  "No Contact,,,,",
].join("\n");

test("import CSV with review, open lead, move stage, see it in the pipeline", async ({ page }) => {
  const id = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  await page.goto("/register");
  await field(page, /^Your name/).fill("E2E Owner");
  await field(page, /^Email/).fill(`leads-${id}@example.test`);
  await field(page, /^Password/).fill("correct-horse-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await field(page, /^Workspace name/).fill(`Workspace ${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(page, "Active tenant")).toContainText(`Workspace ${id}`);

  await page.getByRole("link", { name: "Leads", exact: true }).click();
  await expect(page.getByText("No leads found.")).toBeVisible();
  await page.getByRole("link", { name: "Import CSV" }).click();

  const upload = page.getByRole("form", { name: "Upload leads" });
  await field(upload, /^CSV file/).setInputFiles({
    name: "leads.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(CSV),
  });
  await upload.getByRole("button", { name: "Upload and continue" }).click();

  const mapping = page.getByRole("form", { name: "Match columns" });
  await expect(field(mapping, "Full name")).toHaveValue("Name");
  await expect(field(mapping, "Company website")).toHaveValue("Website");
  await mapping.getByRole("button", { name: "Check rows" }).click();

  const summary = page.getByTestId("import-summary");
  await expect(summary).toContainText("New leads2");
  await expect(summary).toContainText("Have problems1");
  await expect(summary).toContainText("Repeated in file1");
  await expect(summary).toContainText("Possible duplicates1");
  await expect(page.getByTestId("row-6")).toContainText("Give an email address or a phone number.");
  await expect(page.getByTestId("row-5")).toContainText("Same email as row 4");
  await expect(page.getByText("Decide on 1 possible duplicate first.")).toBeVisible();

  await page
    .getByRole("group", { name: "Decision for row 3" })
    .getByRole("button", { name: "Skip" })
    .click();
  await page.getByRole("button", { name: "Import 2 leads" }).click();
  await expect(page.getByTestId("import-status")).toHaveText("Imported");
  await expect(summary).toContainText("Created2");

  await page.getByRole("link", { name: "View imported leads" }).click();
  await expect(page.getByRole("link", { name: "Ravi Kumar" })).toBeVisible();
  await page.getByRole("link", { name: "Asha Rao" }).click();
  await expect(page.getByTestId("lead-source")).toContainText("Imported from leads.csv (row 2)");
  await field(page, "Stage").selectOption("qualified");
  await expect(page.getByTestId("lead-stage")).toHaveText("Qualified");
  await expect(page.getByTestId("timeline")).toContainText("Stage changed from New to Qualified");

  await page.getByRole("link", { name: "Pipeline", exact: true }).first().click();
  await expect(page.getByTestId("column-qualified")).toContainText("Asha Rao");
  await expect(page.getByTestId("column-new")).toContainText("Ravi Kumar");
});
