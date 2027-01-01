import type { Page, Route } from "@playwright/test";

import type { Capabilities, Repository, Task, TaskEvent } from "../src/lib/types";

export const REPO_ID = "9261970d-132e-4c32-b69d-243a00b4f021";
export const TASK_ID = "88ca1c4e-3446-4c9d-8394-61ef43a14a8e";
const now = new Date().toISOString();

export const capabilities: Capabilities = {
  llm_provider: "openai_compatible",
  llm_model: "llama3.2",
  embedding_model: "nomic-embed-text",
  sandbox: "local",
  github_token: false,
  plan_approval_required: true,
  max_review_iterations: 3,
};

export const repository: Repository = {
  id: REPO_ID,
  name: "demo-calculator",
  source_url: "/tmp/demo-calculator",
  github_owner: null,
  github_repo: null,
  default_branch: "main",
  head_commit: "cd0d9f3aa1",
  status: "ready",
  status_detail: null,
  file_count: 3,
  chunk_count: 7,
  embedding_model: "nomic-embed-text",
  languages: { python: 2, toml: 1 },
  created_at: now,
  indexed_at: now,
};

export function planTask(overrides: Partial<Task> = {}): Task {
  return {
    id: TASK_ID,
    repository_id: REPO_ID,
    title: "Reject division by zero",
    description: "divide(1, 0) should raise ValueError.",
    status: "awaiting_plan_approval",
    status_detail: null,
    issue_number: null,
    iteration: 0,
    pr_url: null,
    input_tokens: 574,
    output_tokens: 296,
    created_at: now,
    updated_at: now,
    branch_name: "repopilot/reject-division-by-zero-88ca1c4e",
    base_commit: "cd0d9f3aa1",
    plan: {
      summary: "Raise ValueError for a zero denominator",
      steps: [
        { title: "Guard the denominator", description: "Raise before dividing.", files: ["calculator.py"] },
      ],
      files_to_read: ["calculator.py"],
      files_to_change: ["calculator.py"],
      test_strategy: "Add a pytest case for divide(1, 0).",
      risks: [],
    },
    review: null,
    test_result: null,
    diff: null,
    running: false,
    ...overrides,
  };
}

export function statusEvent(id: number, status: string): TaskEvent {
  return { id, type: "status", agent: null, message: `Status → ${status}`, data: { status }, created_at: now };
}

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

export interface MockApi {
  requests: { method: string; path: string; body: unknown }[];
  task: Task;
  repositories: Repository[];
}

/** Serve the RepoPilot API from memory for everything the browser asks the Next proxy for. */
export async function mockApi(page: Page, initial: Partial<MockApi> = {}): Promise<MockApi> {
  const state: MockApi = {
    requests: [],
    task: initial.task ?? planTask(),
    repositories: initial.repositories ?? [repository],
  };

  await page.route("**/api/rp/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api\/rp/, "");
    const method = request.method();
    state.requests.push({ method, path, body: request.postDataJSON() as unknown });

    if (path === "/capabilities") return json(route, capabilities);
    if (path === "/repositories" && method === "GET") return json(route, state.repositories);
    if (path === "/repositories" && method === "POST") {
      return json(route, { error: { code: "validation_error", message: "Not a git repository" } }, 422);
    }
    if (path === `/repositories/${REPO_ID}`) return json(route, repository);
    if (path === `/repositories/${REPO_ID}/memories`) return json(route, []);
    if (path === "/tasks" && method === "GET") return json(route, [state.task]);
    if (path === `/tasks/${TASK_ID}`) return json(route, state.task);
    if (path === `/tasks/${TASK_ID}/events`) return json(route, []);
    if (path === `/tasks/${TASK_ID}/stream`) {
      const events = [statusEvent(1, "queued"), statusEvent(2, state.task.status)];
      const body = events.map((e) => `id: ${e.id}\nevent: task_event\ndata: ${JSON.stringify(e)}\n\n`).join("");
      return route.fulfill({ status: 200, contentType: "text/event-stream", body });
    }
    if (path === `/tasks/${TASK_ID}/approval` && method === "POST") {
      state.task = { ...state.task, status: "implementing", running: true };
      return json(route, state.task);
    }
    return json(route, { error: { code: "not_found", message: `No mock for ${method} ${path}` } }, 404);
  });
  return state;
}
