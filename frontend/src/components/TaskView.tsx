"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { useResource } from "@/hooks/useResource";
import { useTaskStream } from "@/hooks/useTaskStream";
import { api } from "@/lib/api";
import { compactNumber, TERMINAL_STATUSES } from "@/lib/format";
import type { Plan, Review, TestResult } from "@/lib/types";

import { ApprovalBar } from "./ApprovalBar";
import { DiffViewer } from "./DiffViewer";
import { Pipeline } from "./Pipeline";
import { TaskStatusBadge } from "./StatusBadge";
import { Timeline } from "./Timeline";
import { Badge, Button, Card, ErrorState, Skeleton } from "./ui";

function PlanCard({ plan }: { plan: Plan }) {
  return (
    <Card title="Plan">
      <div className="flex flex-col gap-5 text-sm">
        <p className="leading-relaxed">{plan.summary}</p>
        <ol className="flex flex-col gap-3">
          {plan.steps.map((step, index) => (
            <li key={index} className="flex gap-3">
              <span className="grid size-6 shrink-0 place-items-center rounded-full bg-accent-soft text-xs font-medium text-accent">
                {index + 1}
              </span>
              <div className="min-w-0">
                <p className="font-medium">{step.title}</p>
                <p className="text-muted">{step.description}</p>
                {step.files.length > 0 && (
                  <p className="mt-1 flex flex-wrap gap-1.5">
                    {step.files.map((f) => <code key={f} className="rounded bg-subtle px-1.5 py-0.5 text-xs">{f}</code>)}
                  </p>
                )}
              </div>
            </li>
          ))}
        </ol>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-faint">Test strategy</h3>
            <p className="text-muted">{plan.test_strategy}</p>
          </div>
          {plan.risks.length > 0 && (
            <div>
              <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-faint">Risks</h3>
              <ul className="list-disc pl-4 text-muted">{plan.risks.map((r) => <li key={r}>{r}</li>)}</ul>
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}

function TestsCard({ result }: { result: TestResult }) {
  if (result.skipped) {
    return (
      <Card title="Tests" action={<Badge>Skipped</Badge>}>
        <p className="text-sm text-muted">{result.reason}</p>
      </Card>
    );
  }
  return (
    <Card
      title="Tests"
      action={<Badge tone={result.passed ? "success" : "danger"}>{result.passed ? "Passed" : result.timed_out ? "Timed out" : `Failed · exit ${result.exit_code}`}</Badge>}
    >
      <p className="mb-3 text-xs text-faint">
        <code className="text-fg">{result.command}</code> in the {result.runner} sandbox · {((result.duration_ms ?? 0) / 1000).toFixed(1)}s
      </p>
      <pre className="max-h-72 overflow-auto rounded-lg bg-subtle p-3 font-mono text-xs leading-relaxed">
        {[result.stdout, result.stderr].filter(Boolean).join("\n") || "(no output)"}
      </pre>
    </Card>
  );
}

function ReviewCard({ review }: { review: Review }) {
  return (
    <Card
      title="Automated review"
      action={<Badge tone={review.verdict === "approve" ? "success" : "warning"}>{review.verdict === "approve" ? "Approved" : "Changes requested"}</Badge>}
    >
      <p className="text-sm">{review.summary}</p>
      {review.comments.length > 0 && (
        <ul className="mt-4 flex flex-col gap-2">
          {review.comments.map((c, i) => (
            <li key={i} className="rounded-lg border border-line px-3 py-2 text-sm">
              <div className="mb-1 flex items-center gap-2 text-xs">
                <Badge tone={c.severity === "blocker" || c.severity === "major" ? "danger" : "neutral"}>{c.severity}</Badge>
                <code className="text-faint">{c.path}{c.line ? `:${c.line}` : ""}</code>
              </div>
              <p className="text-muted">{c.comment}</p>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function TaskView() {
  const { id } = useParams<{ id: string }>();
  const task = useResource(() => api.task(id), [id]);
  // Each status change in the stream refreshes the task's plan, diff, tests and review.
  const stream = useTaskStream(id, (event) => {
    if (["status", "plan", "diff", "tests", "review", "pull_request"].includes(event.type)) {
      void task.reload();
    }
  });

  if (task.error) return <ErrorState message={task.error.message} onRetry={() => void task.reload()} />;
  if (!task.data) return <Skeleton className="h-48 w-full" />;
  const t = task.data;
  const terminal = TERMINAL_STATUSES.includes(t.status);
  const awaiting = t.status === "awaiting_plan_approval" || t.status === "awaiting_pr_approval";

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <Link href={`/repositories/${t.repository_id}`} className="text-xs text-faint hover:text-fg">
          ← Repository
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-3">
              <h1 className="text-2xl font-semibold tracking-tight">{t.title}</h1>
              <TaskStatusBadge status={t.status} />
            </div>
            <p className="mt-1 flex flex-wrap gap-x-4 text-sm text-muted">
              {t.branch_name && <span className="font-mono text-xs">{t.branch_name}</span>}
              <span>iteration {t.iteration + 1}</span>
              <span>{compactNumber(t.input_tokens + t.output_tokens)} tokens</span>
              {t.pr_url && <a className="text-accent underline-offset-2 hover:underline" href={t.pr_url}>Pull request ↗</a>}
            </p>
          </div>
          {!terminal && (
            <Button variant="ghost" onClick={async () => { await api.cancel(t.id).catch(() => undefined); await task.reload(); }}>
              Cancel task
            </Button>
          )}
        </div>
        <Pipeline status={t.status} />
        {t.status_detail && (
          <p className={t.status === "failed" ? "text-sm text-danger" : "text-sm text-muted"}>{t.status_detail}</p>
        )}
      </div>

      {awaiting && <ApprovalBar task={t} onDecided={() => void task.reload()} />}

      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <div className="flex min-w-0 flex-col gap-6">
          {t.plan ? <PlanCard plan={t.plan} /> : (
            <Card title="Plan"><p className="text-sm text-muted">The planner agent is reading the repository…</p></Card>
          )}
          {(t.diff || t.plan) && <Card title="Changes"><DiffViewer diff={t.diff} /></Card>}
          {t.test_result && <TestsCard result={t.test_result} />}
          {t.review && <ReviewCard review={t.review} />}
          <Card title="Task">
            <p className="whitespace-pre-wrap text-sm text-muted">{t.description}</p>
          </Card>
        </div>
        <aside className="lg:sticky lg:top-20 lg:self-start">
          <Card title="Activity">
            <Timeline events={stream.events} state={stream.state} />
          </Card>
        </aside>
      </div>
    </div>
  );
}
