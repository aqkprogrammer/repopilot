import type {
  Capabilities,
  Memory,
  Repository,
  SearchResponse,
  Task,
  TaskEvent,
  TaskSummary,
} from "./types";

/** Browser requests go through the Next.js proxy, which adds the API key server-side. */
export const API_BASE = "/api/rp";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "network_error", "Could not reach the RepoPilot API.");
  }
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = (body as { error?: { code?: string; message?: string } } | null)?.error;
    throw new ApiError(
      response.status,
      error?.code ?? "http_error",
      error?.message ?? `Request failed with status ${response.status}`,
    );
  }
  return body as T;
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  capabilities: () => request<Capabilities>("/capabilities"),
  repositories: () => request<Repository[]>("/repositories"),
  repository: (id: string) => request<Repository>(`/repositories/${id}`),
  registerRepository: (source_url: string) =>
    request<Repository>("/repositories", json({ source_url })),
  reindex: (id: string) => request<Repository>(`/repositories/${id}/reindex`, json({})),
  search: (id: string, query: string, limit = 10) =>
    request<SearchResponse>(`/repositories/${id}/search`, json({ query, limit })),
  memories: (id: string) => request<Memory[]>(`/repositories/${id}/memories`),
  putMemory: (id: string, key: string, content: string) =>
    request<Memory>(`/repositories/${id}/memories/${encodeURIComponent(key)}`, {
      method: "PUT",
      body: JSON.stringify({ content }),
    }),
  deleteMemory: (id: string, key: string) =>
    request<void>(`/repositories/${id}/memories/${encodeURIComponent(key)}`, {
      method: "DELETE",
    }),
  tasks: (repositoryId?: string) =>
    request<TaskSummary[]>(`/tasks${repositoryId ? `?repository_id=${repositoryId}` : ""}`),
  task: (id: string) => request<Task>(`/tasks/${id}`),
  events: (id: string) => request<TaskEvent[]>(`/tasks/${id}/events`),
  createTask: (body: {
    repository_id: string;
    title?: string;
    description?: string;
    issue_number?: number;
  }) => request<Task>("/tasks", json(body)),
  decide: (id: string, approve: boolean, comment?: string) =>
    request<Task>(`/tasks/${id}/approval`, json({ approve, comment })),
  cancel: (id: string) => request<Task>(`/tasks/${id}/cancel`, json({})),
};
