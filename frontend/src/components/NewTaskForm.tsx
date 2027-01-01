"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { api, ApiError } from "@/lib/api";
import type { Repository } from "@/lib/types";

import { Button, cn, ErrorState, Field, inputClass, textareaClass } from "./ui";

type Mode = "describe" | "issue";

export function NewTaskForm({ repo }: { repo: Repository }) {
  const router = useRouter();
  const isGitHub = Boolean(repo.github_owner);
  const [mode, setMode] = useState<Mode>("describe");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [issue, setIssue] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string>();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitting(true);
    setError(undefined);
    try {
      const task = await api.createTask(
        mode === "issue"
          ? { repository_id: repo.id, issue_number: Number(issue) }
          : { repository_id: repo.id, title: title.trim(), description: description.trim() },
      );
      router.push(`/tasks/${task.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the task");
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      {isGitHub && (
        <div role="tablist" className="inline-flex w-fit rounded-lg bg-subtle p-1 text-sm">
          {(["describe", "issue"] as const).map((value) => (
            <button
              key={value}
              type="button"
              role="tab"
              aria-selected={mode === value}
              onClick={() => setMode(value)}
              className={cn(
                "rounded-md px-3 py-1 transition",
                mode === value ? "bg-elevated font-medium shadow-sm" : "text-muted",
              )}
            >
              {value === "describe" ? "Describe a change" : "From GitHub issue"}
            </button>
          ))}
        </div>
      )}
      {mode === "issue" ? (
        <Field label="Issue number" hint={`Fetched from ${repo.github_owner}/${repo.github_repo}`}>
          <input
            required
            inputMode="numeric"
            pattern="[0-9]+"
            value={issue}
            onChange={(e) => setIssue(e.target.value)}
            placeholder="42"
            className={cn(inputClass, "max-w-40")}
          />
        </Field>
      ) : (
        <>
          <Field label="Title">
            <input
              required
              maxLength={500}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Reject division by zero in calculator.divide"
              className={inputClass}
            />
          </Field>
          <Field label="What should change?" hint="Be specific about behaviour and constraints.">
            <textarea
              required
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="divide(1, 0) currently raises ZeroDivisionError. It should raise ValueError with a clear message, and existing callers must keep working."
              className={textareaClass}
            />
          </Field>
        </>
      )}
      {error && <ErrorState message={error} />}
      <div className="flex items-center gap-3">
        <Button type="submit" variant="primary" loading={submitting}>
          Start task
        </Button>
        <span className="text-xs text-faint">You approve the plan before any code is written.</span>
      </div>
    </form>
  );
}
