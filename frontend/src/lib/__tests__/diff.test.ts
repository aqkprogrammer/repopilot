import { describe, expect, it } from "vitest";

import { parseUnifiedDiff } from "../diff";

const MODIFIED = `diff --git a/calculator.py b/calculator.py
index 1111111..2222222 100644
--- a/calculator.py
+++ b/calculator.py
@@ -8,3 +8,5 @@ def add(a, b):
 def divide(numerator, denominator):
-    return numerator / denominator
+    if denominator == 0:
+        raise ValueError("denominator must not be zero")
+    return numerator / denominator
`;

describe("parseUnifiedDiff", () => {
  it("numbers old and new lines from the hunk header", () => {
    const [file] = parseUnifiedDiff(MODIFIED);
    expect(file.path).toBe("calculator.py");
    expect(file.status).toBe("modified");
    expect(file.additions).toBe(3);
    expect(file.deletions).toBe(1);
    expect(file.lines.map((l) => [l.kind, l.oldNumber, l.newNumber])).toEqual([
      ["hunk", null, null],
      ["context", 8, 8],
      ["remove", 9, null],
      ["add", null, 9],
      ["add", null, 10],
      ["add", null, 11],
    ]);
  });

  it("detects added, deleted and renamed files", () => {
    const diff = [
      "diff --git a/new.py b/new.py",
      "new file mode 100644",
      "--- /dev/null",
      "+++ b/new.py",
      "@@ -0,0 +1 @@",
      "+x = 1",
      "diff --git a/old.py b/old.py",
      "deleted file mode 100644",
      "--- a/old.py",
      "+++ /dev/null",
      "@@ -1 +0,0 @@",
      "-y = 2",
      "diff --git a/a.py b/b.py",
      "similarity index 100%",
      "rename from a.py",
      "rename to b.py",
    ].join("\n");
    expect(parseUnifiedDiff(diff).map((f) => [f.path, f.status])).toEqual([
      ["new.py", "added"],
      ["old.py", "deleted"],
      ["b.py", "renamed"],
    ]);
  });

  it("keeps removed lines whose text starts with dashes", () => {
    const diff = [
      "diff --git a/notes.md b/notes.md",
      "--- a/notes.md",
      "+++ b/notes.md",
      "@@ -1,2 +1,1 @@",
      "--- a horizontal rule",
      "+++ added emphasis",
      " kept",
    ].join("\n");
    const [file] = parseUnifiedDiff(diff);
    expect(file.deletions).toBe(1);
    expect(file.additions).toBe(1);
    expect(file.lines[1]).toMatchObject({ kind: "remove", text: "-- a horizontal rule" });
    expect(file.lines[2]).toMatchObject({ kind: "add", text: "++ added emphasis" });
  });

  it("returns nothing for an empty diff", () => {
    expect(parseUnifiedDiff("")).toEqual([]);
  });
});
