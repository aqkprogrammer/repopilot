import { describe, expect, it } from "vitest";

import { compactNumber, statusTone, timeAgo } from "../format";

describe("timeAgo", () => {
  const now = Date.parse("2026-01-01T12:00:00Z");
  it.each([
    ["2026-01-01T11:59:30Z", "just now"],
    ["2026-01-01T11:55:00Z", "5m ago"],
    ["2026-01-01T09:00:00Z", "3h ago"],
    ["2025-12-29T12:00:00Z", "3d ago"],
    ["2026-01-01T12:05:00Z", "just now"],
  ])("formats %s as %s", (iso, expected) => {
    expect(timeAgo(iso, now)).toBe(expected);
  });
});

describe("compactNumber", () => {
  it("abbreviates thousands", () => {
    expect(compactNumber(950)).toBe("950");
    expect(compactNumber(15_123)).toBe("15.1K");
  });
});

describe("statusTone", () => {
  it.each([
    ["completed", "success"],
    ["ready", "success"],
    ["failed", "danger"],
    ["rejected", "danger"],
    ["awaiting_plan_approval", "warning"],
    ["needs_attention", "warning"],
    ["cancelled", "neutral"],
    ["implementing", "accent"],
  ])("maps %s to %s", (status, tone) => {
    expect(statusTone(status)).toBe(tone);
  });
});
