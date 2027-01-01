"use client";

import { useMemo, useState } from "react";

import { parseUnifiedDiff } from "@/lib/diff";

import { Badge, cn, EmptyState } from "./ui";

export function DiffViewer({ diff }: { diff: string | null }) {
  const files = useMemo(() => parseUnifiedDiff(diff ?? ""), [diff]);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  if (!files.length) {
    return <EmptyState title="No changes yet" description="The diff appears once the developer agent has edited files." />;
  }
  const toggle = (path: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });

  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-faint">
        {files.length} files · <span className="text-success">+{files.reduce((n, f) => n + f.additions, 0)}</span>{" "}
        <span className="text-danger">−{files.reduce((n, f) => n + f.deletions, 0)}</span>
      </p>
      {files.map((file) => (
        <div key={file.path} className="overflow-hidden rounded-lg border border-line">
          <button
            onClick={() => toggle(file.path)}
            aria-expanded={!collapsed.has(file.path)}
            className="flex w-full items-center gap-3 border-b border-line bg-subtle px-3 py-2 text-left text-xs"
          >
            <span className="font-mono font-medium">{file.path}</span>
            {file.status !== "modified" && <Badge tone={file.status === "deleted" ? "danger" : "success"}>{file.status}</Badge>}
            <span className="ml-auto text-success">+{file.additions}</span>
            <span className="text-danger">−{file.deletions}</span>
          </button>
          {!collapsed.has(file.path) && (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse font-mono text-xs leading-5">
                <tbody>
                  {file.lines.map((line, index) =>
                    line.kind === "hunk" ? (
                      <tr key={index} className="bg-accent-soft/50 text-faint">
                        <td colSpan={3} className="px-3 py-0.5">{line.text}</td>
                      </tr>
                    ) : (
                      <tr
                        key={index}
                        className={cn(line.kind === "add" && "bg-diff-add", line.kind === "remove" && "bg-diff-remove")}
                      >
                        <td className="w-10 select-none px-2 text-right text-faint">{line.oldNumber ?? ""}</td>
                        <td className="w-10 select-none px-2 text-right text-faint">{line.newNumber ?? ""}</td>
                        <td className="whitespace-pre px-3">
                          <span className={cn("mr-2 select-none", line.kind === "add" ? "text-success" : line.kind === "remove" ? "text-danger" : "text-faint")}>
                            {line.kind === "add" ? "+" : line.kind === "remove" ? "−" : " "}
                          </span>
                          {line.text}
                        </td>
                      </tr>
                    ),
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
