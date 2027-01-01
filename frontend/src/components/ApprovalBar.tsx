"use client";

import { useState } from "react";

import { api, ApiError } from "@/lib/api";
import type { Task } from "@/lib/types";

import { Button, ErrorState, inputClass } from "./ui";

export function ApprovalBar({ task, onDecided }: { task: Task; onDecided: () => void }) {
  const [comment, setComment] = useState("");
  const [pending, setPending] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string>();
  const planGate = task.status === "awaiting_plan_approval";

  async function decide(approve: boolean) {
    setPending(approve ? "approve" : "reject");
    setError(undefined);
    try {
      await api.decide(task.id, approve, comment.trim() || undefined);
      onDecided();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not record the decision");
    } finally {
      setPending(null);
    }
  }

  return (
    <div className="animate-in flex flex-col gap-3 rounded-xl border border-warning/40 bg-warning-soft p-4">
      <div>
        <h2 className="text-sm font-semibold">{planGate ? "Review the plan" : "Review the change"}</h2>
        <p className="text-sm text-muted">
          {planGate
            ? "No code has been written yet. Approve to let the developer agent implement this plan."
            : task.pr_url === null && task.branch_name
              ? `Approve to commit on ${task.branch_name} and open a draft pull request if a GitHub token is configured.`
              : "Approve to open the pull request."}
        </p>
      </div>
      <div className="flex flex-col gap-2 sm:flex-row">
        <label htmlFor="decision-comment" className="sr-only">Comment</label>
        <input
          id="decision-comment"
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          placeholder="Optional comment"
          className={inputClass}
        />
        <div className="flex shrink-0 gap-2">
          <Button variant="danger" loading={pending === "reject"} disabled={pending !== null} onClick={() => void decide(false)}>
            Reject
          </Button>
          <Button variant="primary" loading={pending === "approve"} disabled={pending !== null} onClick={() => void decide(true)}>
            {planGate ? "Approve plan" : "Approve & ship"}
          </Button>
        </div>
      </div>
      {error && <ErrorState message={error} />}
    </div>
  );
}
