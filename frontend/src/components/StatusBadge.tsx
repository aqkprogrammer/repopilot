import { ACTIVE_STATUSES, STATUS_LABELS, statusTone } from "@/lib/format";
import type { IndexStatus, TaskStatus } from "@/lib/types";

import { Badge } from "./ui";

export function TaskStatusBadge({ status }: { status: TaskStatus }) {
  return (
    <Badge tone={statusTone(status)} pulse={ACTIVE_STATUSES.includes(status)}>
      {STATUS_LABELS[status]}
    </Badge>
  );
}

const INDEX_LABELS: Record<IndexStatus, string> = {
  pending: "Queued",
  indexing: "Indexing",
  ready: "Indexed",
  failed: "Index failed",
};

export function IndexStatusBadge({ status }: { status: IndexStatus }) {
  return (
    <Badge tone={statusTone(status)} pulse={status === "indexing" || status === "pending"}>
      {INDEX_LABELS[status]}
    </Badge>
  );
}
