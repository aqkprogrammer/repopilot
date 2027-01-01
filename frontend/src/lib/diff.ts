export type DiffLineKind = "add" | "remove" | "context" | "hunk";

export interface DiffLine {
  kind: DiffLineKind;
  text: string;
  oldNumber: number | null;
  newNumber: number | null;
}

export interface DiffFile {
  path: string;
  status: "added" | "deleted" | "modified" | "renamed";
  additions: number;
  deletions: number;
  lines: DiffLine[];
}

const HUNK = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/;

/** Parse `git diff` unified output into files with numbered lines. */
export function parseUnifiedDiff(diff: string): DiffFile[] {
  const files: DiffFile[] = [];
  let current: DiffFile | null = null;
  let oldLine = 0;
  let newLine = 0;
  let inHunk = false;

  for (const raw of diff.split("\n")) {
    if (raw.startsWith("diff --git ")) {
      const match = /^diff --git a\/(.+) b\/(.+)$/.exec(raw);
      current = {
        path: match?.[2] ?? raw.slice(11),
        status: "modified",
        additions: 0,
        deletions: 0,
        lines: [],
      };
      files.push(current);
      inHunk = false;
      continue;
    }
    if (!current) continue;
    if (raw.startsWith("@@")) {
      const match = HUNK.exec(raw);
      oldLine = match ? Number(match[1]) : 0;
      newLine = match ? Number(match[2]) : 0;
      inHunk = true;
      current.lines.push({ kind: "hunk", text: raw, oldNumber: null, newNumber: null });
    } else if (!inHunk) {
      // File header. `---`, `+++` and `index` lines carry nothing the view needs.
      if (raw.startsWith("new file mode")) current.status = "added";
      else if (raw.startsWith("deleted file mode")) current.status = "deleted";
      else if (raw.startsWith("rename from")) current.status = "renamed";
    } else if (raw.startsWith("+")) {
      current.additions += 1;
      current.lines.push({ kind: "add", text: raw.slice(1), oldNumber: null, newNumber: newLine++ });
    } else if (raw.startsWith("-")) {
      current.deletions += 1;
      current.lines.push({ kind: "remove", text: raw.slice(1), oldNumber: oldLine++, newNumber: null });
    } else if (raw.startsWith(" ")) {
      current.lines.push({
        kind: "context",
        text: raw.slice(1),
        oldNumber: oldLine++,
        newNumber: newLine++,
      });
    }
  }
  return files;
}
