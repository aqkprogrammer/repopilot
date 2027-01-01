"use client";

import { type FormEvent, useState } from "react";

import { useResource } from "@/hooks/useResource";
import { api, ApiError } from "@/lib/api";

import { Badge, Button, EmptyState, ErrorState, Field, inputClass } from "./ui";

export function MemoryPanel({ repositoryId }: { repositoryId: string }) {
  const memories = useResource(() => api.memories(repositoryId), [repositoryId]);
  const [key, setKey] = useState("");
  const [content, setContent] = useState("");
  const [error, setError] = useState<string>();

  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      await api.putMemory(repositoryId, key.trim(), content.trim());
      setKey("");
      setContent("");
      setError(undefined);
      await memories.reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save memory");
    }
  }

  async function remove(memoryKey: string) {
    await api.deleteMemory(repositoryId, memoryKey).catch(() => undefined);
    await memories.reload();
  }

  return (
    <div className="flex flex-col gap-5">
      <p className="text-sm text-muted">
        Facts every agent sees for this repository. RepoPilot records some itself, such as the
        test command that last passed.
      </p>
      {memories.error && <ErrorState message={memories.error.message} />}
      {memories.data?.length === 0 && (
        <EmptyState title="No memory yet" description="Add conventions, constraints or commands agents should follow." />
      )}
      <ul className="divide-y divide-line rounded-lg border border-line">
        {memories.data?.map((m) => (
          <li key={m.key} className="flex items-start gap-3 px-4 py-3 text-sm">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs font-medium">{m.key}</span>
                <Badge tone={m.source === "agent" ? "accent" : "neutral"}>{m.source}</Badge>
              </div>
              <p className="mt-1 break-words text-muted">{m.content}</p>
            </div>
            <Button variant="ghost" className="h-7 px-2 text-xs" onClick={() => void remove(m.key)}>
              Remove
            </Button>
          </li>
        ))}
      </ul>
      <form onSubmit={save} className="grid gap-3 sm:grid-cols-[12rem_1fr_auto] sm:items-end">
        <Field label="Key">
          <input required maxLength={255} value={key} onChange={(e) => setKey(e.target.value)} placeholder="style" className={inputClass} />
        </Field>
        <Field label="Content">
          <input required maxLength={4000} value={content} onChange={(e) => setContent(e.target.value)} placeholder="Use dataclasses, not dicts, for domain objects" className={inputClass} />
        </Field>
        <Button type="submit">Save</Button>
      </form>
      {error && <ErrorState message={error} />}
    </div>
  );
}
