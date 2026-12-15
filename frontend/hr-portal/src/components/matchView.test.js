import { describe, expect, it } from "vitest";

import { donutSegments, matchTone, skillCounts } from "./matchView";

describe("matchTone", () => {
  it("labels and colors the score by band", () => {
    expect(matchTone(88).label).toBe("Strong match");
    expect(matchTone(75).label).toBe("Strong match");
    expect(matchTone(62).label).toBe("Partial match");
    expect(matchTone(30).label).toBe("Early match");
    expect(new Set([matchTone(88).color, matchTone(62).color, matchTone(30).color]).size).toBe(3);
  });
});

describe("skillCounts", () => {
  it("counts skills by status", () => {
    const skills = [
      { name: "Python", status: "matched" }, { name: "RAG", status: "matched" },
      { name: "SQL", status: "partial" }, { name: "MLOps", status: "missing" },
    ];
    expect(skillCounts(skills)).toEqual({ matched: 2, partial: 1, missing: 1, total: 4 });
    expect(skillCounts(undefined)).toEqual({ matched: 0, partial: 0, missing: 0, total: 0 });
  });
});

describe("donutSegments", () => {
  it("splits the ring in order, skipping empty statuses", () => {
    const segments = donutSegments({ matched: 6, partial: 0, missing: 2, total: 8 });
    expect(segments.map((s) => s.key)).toEqual(["matched", "missing"]);
    expect(segments.map((s) => s.fraction)).toEqual([0.75, 0.25]);
    expect(segments.map((s) => s.start)).toEqual([0, 0.75]);
  });

  it("is empty when there are no skills", () => {
    expect(donutSegments({ matched: 0, partial: 0, missing: 0, total: 0 })).toEqual([]);
  });
});
