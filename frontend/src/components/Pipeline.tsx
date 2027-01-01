import type { TaskStatus } from "@/lib/types";

import { cn } from "./ui";

const STAGES: Array<{ label: string; statuses: TaskStatus[] }> = [
  { label: "Plan", statuses: ["queued", "planning"] },
  { label: "Approve plan", statuses: ["awaiting_plan_approval"] },
  { label: "Implement", statuses: ["implementing"] },
  { label: "Test", statuses: ["testing"] },
  { label: "Review", statuses: ["reviewing"] },
  { label: "Approve PR", statuses: ["awaiting_pr_approval"] },
  { label: "Ship", statuses: ["creating_pr", "completed"] },
];

export function Pipeline({ status }: { status: TaskStatus }) {
  const current = STAGES.findIndex((stage) => stage.statuses.includes(status));
  const halted = ["failed", "rejected", "cancelled", "needs_attention"].includes(status);
  return (
    <ol className="grid grid-cols-7 gap-1.5" aria-label="Task progress">
      {STAGES.map((stage, index) => {
        const done = status === "completed" || (current >= 0 && index < current);
        const active = index === current && status !== "completed";
        return (
          <li key={stage.label} className="flex flex-col gap-1.5" aria-current={active ? "step" : undefined}>
            <span
              className={cn(
                "h-1 rounded-full transition-colors",
                done ? "bg-accent" : active ? "animate-soft-pulse bg-accent" : halted ? "bg-line" : "bg-line",
              )}
            />
            <span className={cn("hidden text-[11px] sm:block", active ? "font-medium text-fg" : "text-faint")}>{stage.label}</span>
          </li>
        );
      })}
    </ol>
  );
}
