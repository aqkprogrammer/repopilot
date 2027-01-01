import type { TaskStatus } from "./types";

export function timeAgo(iso: string, now: number = Date.now()): string {
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (seconds < 45) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

export function compactNumber(value: number): string {
  return new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(
    value,
  );
}

export const STATUS_LABELS: Record<TaskStatus, string> = {
  queued: "Queued",
  planning: "Planning",
  awaiting_plan_approval: "Plan review",
  implementing: "Implementing",
  testing: "Testing",
  reviewing: "Reviewing",
  awaiting_pr_approval: "PR review",
  creating_pr: "Opening PR",
  completed: "Completed",
  needs_attention: "Needs attention",
  rejected: "Rejected",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const ACTIVE_STATUSES: TaskStatus[] = [
  "queued",
  "planning",
  "implementing",
  "testing",
  "reviewing",
  "creating_pr",
];

export const TERMINAL_STATUSES: TaskStatus[] = [
  "completed",
  "needs_attention",
  "rejected",
  "failed",
  "cancelled",
];

export type Tone = "neutral" | "accent" | "success" | "warning" | "danger";

export function statusTone(status: string): Tone {
  if (status === "completed" || status === "ready") return "success";
  if (status === "failed" || status === "rejected") return "danger";
  if (status.startsWith("awaiting") || status === "needs_attention") return "warning";
  if (status === "cancelled" || status === "pending") return "neutral";
  return "accent";
}
