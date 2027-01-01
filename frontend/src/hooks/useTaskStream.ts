"use client";

import { useEffect, useState } from "react";

import { API_BASE } from "@/lib/api";
import { TERMINAL_STATUSES } from "@/lib/format";
import type { TaskEvent, TaskStatus } from "@/lib/types";

export type StreamState = "connecting" | "live" | "closed" | "error";

interface Store {
  taskId: string;
  events: TaskEvent[];
  state: StreamState;
}

/**
 * Subscribe to a task's server-sent events. The server replays history first, so the
 * returned list is always the complete timeline. EventSource reconnects automatically and
 * sends Last-Event-ID, so no events are duplicated or lost across reconnects.
 */
export function useTaskStream(taskId: string, onEvent?: (event: TaskEvent) => void) {
  const [store, setStore] = useState<Store>({ taskId, events: [], state: "connecting" });

  useEffect(() => {
    const source = new EventSource(`${API_BASE}/tasks/${taskId}/stream`);
    let finished = false;
    const update = (fn: (current: Store) => Store) =>
      setStore((previous) =>
        fn(previous.taskId === taskId ? previous : { taskId, events: [], state: "connecting" }),
      );

    source.onopen = () => update((s) => ({ ...s, state: "live" }));
    source.addEventListener("task_event", (message) => {
      const event = JSON.parse((message as MessageEvent<string>).data) as TaskEvent;
      update((s) =>
        s.events.some((e) => e.id === event.id) ? s : { ...s, events: [...s.events, event] },
      );
      onEvent?.(event);
      const status = event.type === "status" ? (event.data.status as TaskStatus) : null;
      if (status && TERMINAL_STATUSES.includes(status)) {
        // Terminal: the server ends the stream; close so EventSource does not reconnect.
        finished = true;
        source.close();
        update((s) => ({ ...s, state: "closed" }));
      }
    });
    source.onerror = () => {
      if (finished || source.readyState === EventSource.CLOSED) {
        source.close();
        update((s) => ({ ...s, state: "closed" }));
      } else {
        update((s) => ({ ...s, state: "error" }));
      }
    };
    return () => {
      finished = true;
      source.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [taskId]);

  const current = store.taskId === taskId ? store : { events: [], state: "connecting" as const };
  return { events: current.events, state: current.state };
}
