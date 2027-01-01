"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { useResource } from "@/hooks/useResource";
import { api } from "@/lib/api";
import { compactNumber, timeAgo } from "@/lib/format";

import { MemoryPanel } from "./MemoryPanel";
import { NewTaskForm } from "./NewTaskForm";
import { SearchPanel } from "./SearchPanel";
import { IndexStatusBadge, TaskStatusBadge } from "./StatusBadge";
import { Button, Card, cn, EmptyState, ErrorState, Skeleton } from "./ui";

const TABS = ["Tasks", "Search", "Memory"] as const;
type Tab = (typeof TABS)[number];

export function RepositoryView() {
  const { id } = useParams<{ id: string }>();
  const [tab, setTab] = useState<Tab>("Tasks");
  const repo = useResource(() => api.repository(id), [id], (data) =>
    data?.status === "pending" || data?.status === "indexing" ? 2000 : null,
  );
  const tasks = useResource(() => api.tasks(id), [id], 5000);
  const busy = repo.data?.status === "pending" || repo.data?.status === "indexing";

  if (repo.error) return <ErrorState message={repo.error.message} onRetry={() => void repo.reload()} />;
  if (!repo.data) return <Skeleton className="h-40 w-full" />;
  const r = repo.data;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <Link href="/" className="text-xs text-faint hover:text-fg">
          ← Repositories
        </Link>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 items-center gap-3">
            <h1 className="truncate text-2xl font-semibold tracking-tight">{r.name}</h1>
            <IndexStatusBadge status={r.status} />
          </div>
          <Button
            onClick={async () => {
              await api.reindex(r.id).catch(() => undefined);
              await repo.reload();
            }}
            disabled={busy}
          >
            Re-index
          </Button>
        </div>
        <dl className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-muted">
          <div><dt className="sr-only">Branch</dt><dd>{r.default_branch ?? "—"} @ <span className="font-mono">{r.head_commit?.slice(0, 7) ?? "—"}</span></dd></div>
          <div><dt className="sr-only">Files</dt><dd>{compactNumber(r.file_count)} files · {compactNumber(r.chunk_count)} chunks</dd></div>
          <div><dt className="sr-only">Search</dt><dd>{r.embedding_model ? `embeddings: ${r.embedding_model}` : "keyword search only"}</dd></div>
          {r.indexed_at && <div><dt className="sr-only">Indexed</dt><dd>indexed {timeAgo(r.indexed_at)}</dd></div>}
        </dl>
        {r.status === "failed" && r.status_detail && <ErrorState message={r.status_detail} />}
      </div>

      <div role="tablist" aria-label="Repository sections" className="flex gap-1 border-b border-line">
        {TABS.map((name) => (
          <button
            key={name}
            role="tab"
            aria-selected={tab === name}
            onClick={() => setTab(name)}
            className={cn(
              "-mb-px border-b-2 px-3 pb-2.5 text-sm transition",
              tab === name ? "border-accent font-medium text-fg" : "border-transparent text-muted hover:text-fg",
            )}
          >
            {name}
          </button>
        ))}
      </div>

      {tab === "Tasks" && (
        <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
          <Card title="New task">
            {r.status === "ready" ? (
              <NewTaskForm repo={r} />
            ) : (
              <p className="text-sm text-muted">Tasks can start once indexing has finished.</p>
            )}
          </Card>
          <Card title="Task history">
            {tasks.data?.length === 0 ? (
              <EmptyState title="No tasks yet" description="Tasks you start appear here with their live status." />
            ) : (
              <ul className="-my-2 divide-y divide-line">
                {tasks.data?.map((t) => (
                  <li key={t.id}>
                    <Link href={`/tasks/${t.id}`} className="flex flex-col gap-1 py-2.5 hover:text-accent">
                      <span className="truncate text-sm">{t.title}</span>
                      <span className="flex items-center gap-2">
                        <TaskStatusBadge status={t.status} />
                        <span className="text-xs text-faint">{timeAgo(t.updated_at)}</span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
      {tab === "Search" && (
        <Card title="Code search">
          {r.status === "ready" ? <SearchPanel repositoryId={r.id} /> : <p className="text-sm text-muted">Search is available after indexing.</p>}
        </Card>
      )}
      {tab === "Memory" && (
        <Card title="Repository memory">
          <MemoryPanel repositoryId={r.id} />
        </Card>
      )}
    </div>
  );
}
