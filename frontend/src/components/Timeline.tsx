import type { StreamState } from "@/hooks/useTaskStream";
import { STATUS_LABELS } from "@/lib/format";
import type { TaskEvent, TaskStatus } from "@/lib/types";

import { Badge, cn } from "./ui";

const AGENT_COLORS: Record<string, string> = {
  planner: "text-accent",
  developer: "text-success",
  tester: "text-warning",
  reviewer: "text-fg",
};

function describe(event: TaskEvent): string {
  if (event.type === "status") return `Status → ${STATUS_LABELS[event.data.status as TaskStatus] ?? event.message}`;
  if (event.type === "llm_call") {
    const d = event.data as { input_tokens?: number; output_tokens?: number; latency_ms?: number };
    return `${event.message} · ${d.input_tokens ?? 0}↑ ${d.output_tokens ?? 0}↓ tokens · ${((d.latency_ms ?? 0) / 1000).toFixed(1)}s`;
  }
  return event.message;
}

export function Timeline({ events, state }: { events: TaskEvent[]; state: StreamState }) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between text-xs text-faint">
        <span>{events.length} events</span>
        <Badge tone={state === "live" ? "success" : state === "error" ? "warning" : "neutral"} pulse={state === "live"}>
          {state === "live" ? "Live" : state === "closed" ? "Finished" : state === "error" ? "Reconnecting" : "Connecting"}
        </Badge>
      </div>
      <ol className="relative flex flex-col gap-3 border-l border-line pl-4" aria-live="polite">
        {events.map((event) => (
          <li key={event.id} className="animate-in relative">
            <span
              aria-hidden
              className={cn(
                "absolute -left-[21px] top-1.5 size-2.5 rounded-full border-2 border-elevated",
                event.type === "error" ? "bg-danger" : event.type === "approval" ? "bg-warning" : "bg-line-strong",
              )}
            />
            <div className="flex items-baseline gap-2 text-xs">
              {event.agent && <span className={cn("font-medium capitalize", AGENT_COLORS[event.agent])}>{event.agent}</span>}
              <time className="text-faint" dateTime={event.created_at}>
                {new Date(event.created_at).toLocaleTimeString()}
              </time>
            </div>
            <p className={cn("text-sm", event.type === "error" ? "text-danger" : "text-muted")}>{describe(event)}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}
