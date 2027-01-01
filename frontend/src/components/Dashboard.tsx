"use client";

import Link from "next/link";

import { useResource } from "@/hooks/useResource";
import { api } from "@/lib/api";
import { compactNumber, timeAgo } from "@/lib/format";
import type { Repository } from "@/lib/types";

import { CapabilityStrip } from "./CapabilityStrip";
import { RegisterRepository } from "./RegisterRepository";
import { IndexStatusBadge, TaskStatusBadge } from "./StatusBadge";
import { Card, EmptyState, ErrorState, Skeleton } from "./ui";

function LanguageBar({ languages }: { languages: Record<string, number> }) {
  const entries = Object.entries(languages).slice(0, 4);
  const total = entries.reduce((sum, [, count]) => sum + count, 0);
  if (!total) return null;
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted">
      {entries.map(([language, count]) => (
        <span key={language}>
          {language} <span className="text-faint">{Math.round((count / total) * 100)}%</span>
        </span>
      ))}
    </div>
  );
}

function RepositoryCard({ repo }: { repo: Repository }) {
  return (
    <Link
      href={`/repositories/${repo.id}`}
      className="group flex flex-col gap-3 rounded-xl border border-line bg-elevated p-4 shadow-card transition hover:border-line-strong hover:-translate-y-px"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="truncate font-medium group-hover:text-accent">{repo.name}</h3>
          <p className="truncate text-xs text-faint">{repo.default_branch ?? "—"} · {repo.head_commit?.slice(0, 7) ?? "not indexed"}</p>
        </div>
        <IndexStatusBadge status={repo.status} />
      </div>
      <LanguageBar languages={repo.languages} />
      <div className="flex gap-4 text-xs text-muted">
        <span>{compactNumber(repo.file_count)} files</span>
        <span>{compactNumber(repo.chunk_count)} chunks</span>
        {repo.indexed_at && <span className="ml-auto text-faint">{timeAgo(repo.indexed_at)}</span>}
      </div>
      {repo.status === "failed" && repo.status_detail && (
        <p className="line-clamp-2 text-xs text-danger">{repo.status_detail}</p>
      )}
    </Link>
  );
}

export function Dashboard() {
  // Poll only while an index job is running.
  const repos = useResource(api.repositories, [], (data) =>
    data?.some((r) => r.status === "pending" || r.status === "indexing") ? 2000 : null,
  );
  const list = repos.data;
  const tasks = useResource(() => api.tasks(), [], 5000);

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">Repositories</h1>
        <p className="max-w-2xl text-sm text-muted">
          Index a codebase, then hand RepoPilot a task. It plans, edits, tests and reviews the
          change in an isolated worktree, and waits for your approval before anything leaves it.
        </p>
      </div>

      <CapabilityStrip />

      <Card title="Add a repository">
        <RegisterRepository onRegistered={() => void repos.reload()} />
      </Card>

      {repos.error ? (
        <ErrorState message={repos.error.message} onRetry={() => void repos.reload()} />
      ) : !list ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-32" />
          ))}
        </div>
      ) : list.length === 0 ? (
        <EmptyState
          title="No repositories yet"
          description="Paste a GitHub URL or the absolute path of a local git repository above. Indexing usually takes seconds."
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {list.map((repo) => (
            <RepositoryCard key={repo.id} repo={repo} />
          ))}
        </div>
      )}

      {tasks.data && tasks.data.length > 0 && (
        <Card title="Recent tasks">
          <ul className="-my-2 divide-y divide-line">
            {tasks.data.slice(0, 8).map((task) => (
              <li key={task.id}>
                <Link
                  href={`/tasks/${task.id}`}
                  className="flex items-center justify-between gap-4 py-2.5 text-sm hover:text-accent"
                >
                  <span className="truncate">{task.title}</span>
                  <span className="flex shrink-0 items-center gap-3">
                    <span className="text-xs text-faint">{timeAgo(task.updated_at)}</span>
                    <TaskStatusBadge status={task.status} />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
