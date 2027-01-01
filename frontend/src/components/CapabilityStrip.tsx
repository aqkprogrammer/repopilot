"use client";

import { useResource } from "@/hooks/useResource";
import { api } from "@/lib/api";

import { cn, Skeleton } from "./ui";

function Item({ label, value, ok }: { label: string; value: string; ok: boolean }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <span className="text-xs text-faint">{label}</span>
      <span className={cn("truncate text-sm font-medium", ok ? "text-fg" : "text-warning")}>
        {value}
      </span>
    </div>
  );
}

/** Shows exactly which integrations are configured, so nothing looks more capable than it is. */
export function CapabilityStrip() {
  const { data, error } = useResource(api.capabilities, []);
  if (error) return null;
  if (!data) return <Skeleton className="h-16 w-full" />;
  return (
    <div className="grid grid-cols-2 gap-4 rounded-xl border border-line bg-elevated px-5 py-3.5 shadow-card sm:grid-cols-4">
      <Item
        label="LLM"
        ok={data.llm_provider !== "none"}
        value={data.llm_provider === "none" ? "Not configured" : (data.llm_model ?? data.llm_provider)}
      />
      <Item
        label="Search"
        ok
        value={data.embedding_model ? `Hybrid · ${data.embedding_model}` : "Keyword (no embeddings)"}
      />
      <Item
        label="Test sandbox"
        ok={data.sandbox !== "disabled"}
        value={data.sandbox === "disabled" ? "Disabled" : data.sandbox}
      />
      <Item
        label="Pull requests"
        ok={data.github_token}
        value={data.github_token ? "GitHub token set" : "Local commits only"}
      />
    </div>
  );
}
