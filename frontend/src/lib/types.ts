export type IndexStatus = "pending" | "indexing" | "ready" | "failed";

export type TaskStatus =
  | "queued"
  | "planning"
  | "awaiting_plan_approval"
  | "implementing"
  | "testing"
  | "reviewing"
  | "awaiting_pr_approval"
  | "creating_pr"
  | "completed"
  | "needs_attention"
  | "rejected"
  | "failed"
  | "cancelled";

export interface Repository {
  id: string;
  name: string;
  source_url: string;
  github_owner: string | null;
  github_repo: string | null;
  default_branch: string | null;
  head_commit: string | null;
  status: IndexStatus;
  status_detail: string | null;
  file_count: number;
  chunk_count: number;
  embedding_model: string | null;
  languages: Record<string, number>;
  created_at: string;
  indexed_at: string | null;
}

export interface SearchHit {
  chunk_id: number;
  path: string;
  symbol: string | null;
  kind: string;
  language: string | null;
  start_line: number;
  end_line: number;
  content: string;
  score: number;
  matched_by: string[];
}

export interface SearchResponse {
  query: string;
  modes: string[];
  hits: SearchHit[];
}

export interface Memory {
  key: string;
  content: string;
  source: string;
  updated_at: string;
}

export interface PlanStep {
  title: string;
  description: string;
  files: string[];
}

export interface Plan {
  summary: string;
  steps: PlanStep[];
  files_to_read: string[];
  files_to_change: string[];
  test_strategy: string;
  risks: string[];
}

export interface ReviewComment {
  path: string;
  line: number | null;
  severity: "blocker" | "major" | "minor" | "nit";
  comment: string;
}

export interface Review {
  verdict: "approve" | "request_changes";
  summary: string;
  comments: ReviewComment[];
}

export interface TestResult {
  skipped?: boolean;
  reason?: string;
  command?: string;
  runner?: string;
  exit_code?: number;
  stdout?: string;
  stderr?: string;
  duration_ms?: number;
  timed_out?: boolean;
  passed?: boolean;
}

export interface TaskSummary {
  id: string;
  repository_id: string;
  title: string;
  status: TaskStatus;
  status_detail: string | null;
  issue_number: number | null;
  iteration: number;
  pr_url: string | null;
  input_tokens: number;
  output_tokens: number;
  created_at: string;
  updated_at: string;
}

export interface Task extends TaskSummary {
  description: string;
  branch_name: string | null;
  base_commit: string | null;
  plan: Plan | null;
  review: Review | null;
  test_result: TestResult | null;
  diff: string | null;
  running: boolean;
}

export interface TaskEvent {
  id: number;
  task_id?: string;
  type: string;
  agent: string | null;
  message: string;
  data: Record<string, unknown>;
  created_at: string;
}

export interface Capabilities {
  llm_provider: string;
  llm_model: string | null;
  embedding_model: string | null;
  sandbox: string;
  github_token: boolean;
  plan_approval_required: boolean;
  max_review_iterations: number;
}
