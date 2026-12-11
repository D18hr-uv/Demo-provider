import { expect, test, type Locator, type Page } from "@playwright/test";

const field = (scope: Page | Locator, label: string | RegExp) =>
  scope.getByLabel(label, { exact: typeof label === "string" }).filter({ visible: true });

const unique = () => `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;

const FAQ = [
  "Course FAQ",
  "",
  "Every learner gets weekly one-to-one mentoring sessions with an industry analyst.",
  "",
  "The course runs for sixteen weeks with live evening classes.",
].join("\n");

async function ask(page: Page, question: string) {
  const form = page.getByRole("form", { name: "Ask a question" });
  await field(form, "Question").fill(question);
  await form.getByRole("button", { name: "Ask" }).click();
}

test("upload, approve, ask with citations, abstain, delete", async ({ page }) => {
  const id = unique();
  await page.goto("/register");
  await field(page, /^Your name/).fill("E2E Owner");
  await field(page, /^Email/).fill(`kb-${id}@example.test`);
  await field(page, /^Password/).fill("correct-horse-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await field(page, /^Workspace name/).fill(`Workspace ${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(field(page, "Active tenant")).toContainText(`Workspace ${id}`);

  await page.getByRole("link", { name: "Knowledge", exact: true }).click();
  await expect(page.getByText("No documents yet.")).toBeVisible();

  const upload = page.getByRole("form", { name: "Upload a document" });
  await upload.getByRole("button", { name: "Upload" }).click();
  await expect(upload.getByText("Choose a file.")).toBeVisible();

  await field(upload, /^File/).setInputFiles({
    name: "faq.md",
    mimeType: "text/markdown",
    buffer: Buffer.from(FAQ),
  });
  await field(upload, /^Title/).fill("Course FAQ");
  await field(upload, "Rights to use").selectOption("owned");
  await upload.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByTestId("status-Course FAQ")).toHaveText("Ready — needs approval");

  // Not approved yet: nothing to answer from.
  await ask(page, "Do learners get one-to-one mentoring?");
  await expect(page.getByTestId("ask-result")).toContainText("Not enough evidence");

  await page.getByRole("link", { name: "Course FAQ" }).click();
  await expect(page.getByText("Part 1", { exact: true })).toBeVisible();
  await expect(page.getByText(/Simulated locally/)).toBeVisible();
  await page.getByRole("button", { name: "Approve for agents" }).click();
  await expect(page.getByTestId("source-status")).toHaveText("Approved");

  await page.getByRole("link", { name: "Knowledge", exact: true }).click();
  await ask(page, "Do learners get one-to-one mentoring?");
  const result = page.getByTestId("ask-result");
  await expect(result).toContainText("Answered from sources");
  await expect(result).toContainText("mentoring");
  await expect(result.getByRole("link", { name: "Course FAQ" })).toBeVisible();

  await ask(page, "What is the refund policy for hardware returns?");
  await expect(result).toContainText("Not enough evidence");

  await page.getByRole("link", { name: "Course FAQ" }).first().click();
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Confirm delete" }).click();
  await expect(page.getByTestId("source-status")).toHaveText("Deleted");
  await expect(page.getByText("No parts.")).toBeVisible();

  await page.getByRole("link", { name: "Knowledge", exact: true }).click();
  await ask(page, "Do learners get one-to-one mentoring?");
  await expect(page.getByTestId("ask-result")).toContainText("Not enough evidence");
});
