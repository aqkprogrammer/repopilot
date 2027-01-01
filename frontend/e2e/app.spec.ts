import { expect, test } from "@playwright/test";

import { mockApi, planTask, REPO_ID, TASK_ID } from "./fixtures";

test("dashboard lists repositories, capabilities and recent tasks", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Repositories" })).toBeVisible();
  await expect(page.getByText("llama3.2")).toBeVisible();
  await expect(page.getByText("Hybrid · nomic-embed-text")).toBeVisible();
  await expect(page.getByRole("link", { name: /demo-calculator/ })).toBeVisible();
  await expect(page.getByText("Reject division by zero")).toBeVisible();
});

test("registering a repository shows the API's error message", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto("/");

  await page.getByPlaceholder(/github\.com\/owner\/repo/).fill("/not/a/repo");
  await page.getByRole("button", { name: "Index repository" }).click();

  await expect(page.getByText("Not a git repository")).toBeVisible();
  expect(api.requests).toContainEqual({ method: "POST", path: "/repositories", body: { source_url: "/not/a/repo" } });
});

test("dashboard shows an empty state with no repositories", async ({ page }) => {
  await mockApi(page, { repositories: [] });
  await page.goto("/");
  await expect(page.getByText(/no repositories/i)).toBeVisible();
});

test("approving a plan sends the decision and the comment", async ({ page }) => {
  const api = await mockApi(page, { task: planTask() });
  await page.goto(`/tasks/${TASK_ID}`);

  await expect(page.getByRole("heading", { name: "Reject division by zero" })).toBeVisible();
  await expect(page.getByText("Guard the denominator")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Review the plan" })).toBeVisible();

  await page.getByLabel("Comment").fill("Keep the message short");
  await page.getByRole("button", { name: "Approve plan" }).click();

  await expect.poll(() => api.requests.find((r) => r.path.endsWith("/approval"))?.body).toEqual({
    approve: true,
    comment: "Keep the message short",
  });
  await expect(page.getByRole("heading", { name: "Review the plan" })).toBeHidden();
});

test("a task that needs attention shows its detail and diff", async ({ page }) => {
  await mockApi(page, {
    task: planTask({
      status: "needs_attention",
      status_detail: "No approved, passing change after 3 iterations",
      iteration: 3,
      diff: [
        "diff --git a/calculator.py b/calculator.py",
        "--- a/calculator.py",
        "+++ b/calculator.py",
        "@@ -1,2 +1,3 @@",
        " def divide(a, b):",
        "+    if b == 0: raise ValueError('b must not be zero')",
        "     return a / b",
      ].join("\n"),
    }),
  });
  await page.goto(`/tasks/${TASK_ID}`);

  await expect(page.getByText("No approved, passing change after 3 iterations")).toBeVisible();
  await expect(page.getByText("if b == 0: raise ValueError('b must not be zero')")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve plan" })).toHaveCount(0);
});

test("repository page lists the repository's tasks", async ({ page }) => {
  await mockApi(page);
  await page.goto(`/repositories/${REPO_ID}`);
  await expect(page.getByRole("heading", { name: "demo-calculator" })).toBeVisible();
  await expect(page.getByText("Reject division by zero")).toBeVisible();
});

test("theme toggle switches to dark mode and persists", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  const html = page.locator("html");
  const wasDark = (await html.getAttribute("class"))?.includes("dark") ?? false;
  await page.getByRole("button", { name: /theme|dark|light/i }).click();
  await expect(html).toHaveClass(wasDark ? /^(?!.*\bdark\b)/ : /\bdark\b/);
  await page.reload();
  await expect(html).toHaveClass(wasDark ? /^(?!.*\bdark\b)/ : /\bdark\b/);
});
