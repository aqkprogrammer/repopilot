"use client";

import { type FormEvent, useState } from "react";

import { api, ApiError } from "@/lib/api";
import type { SearchResponse } from "@/lib/types";

import { Badge, Button, EmptyState, ErrorState, inputClass } from "./ui";

export function SearchPanel({ repositoryId }: { repositoryId: string }) {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<SearchResponse>();
  const [error, setError] = useState<string>();
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    setError(undefined);
    try {
      setResult(await api.search(repositoryId, query.trim(), 12));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Search failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <form onSubmit={submit} className="flex gap-2" role="search">
        <label htmlFor="code-search" className="sr-only">
          Search code
        </label>
        <input
          id="code-search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Where do we validate API keys?"
          className={inputClass}
        />
        <Button type="submit" loading={loading}>
          Search
        </Button>
      </form>
      {error && <ErrorState message={error} />}
      {result && (
        <p className="text-xs text-faint">
          {result.hits.length} results · {result.modes.join(" + ")} retrieval, fused with RRF
        </p>
      )}
      {result?.hits.length === 0 && (
        <EmptyState title="No matches" description="Try different terms or an identifier name." />
      )}
      <ol className="flex flex-col gap-3">
        {result?.hits.map((hit) => (
          <li key={hit.chunk_id} className="overflow-hidden rounded-lg border border-line">
            <div className="flex flex-wrap items-center gap-2 border-b border-line bg-subtle px-3 py-2 text-xs">
              <span className="font-mono font-medium">{hit.path}</span>
              <span className="text-faint">
                L{hit.start_line}–{hit.end_line}
              </span>
              {hit.symbol && <span className="font-mono text-accent">{hit.symbol}</span>}
              <span className="ml-auto flex gap-1">
                {hit.matched_by.map((m) => (
                  <Badge key={m} tone={m === "semantic" ? "accent" : "neutral"}>
                    {m}
                  </Badge>
                ))}
              </span>
            </div>
            <pre className="max-h-64 overflow-auto px-3 py-2 font-mono text-xs leading-relaxed">
              {hit.content}
            </pre>
          </li>
        ))}
      </ol>
    </div>
  );
}
