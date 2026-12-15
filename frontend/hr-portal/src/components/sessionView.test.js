import { describe, expect, it } from "vitest";

import { createStep, dashboardStats, roleTitle, statusStyle } from "./sessionView";

describe("roleTitle", () => {
  it("uses the first non-empty line of the job description", () => {
    expect(roleTitle("\n  AI Engineer \nWe are hiring.")).toBe("AI Engineer");
    expect(roleTitle("")).toBe("Practice interview");
    expect(roleTitle("x".repeat(120))).toHaveLength(90);
  });
});

describe("dashboardStats", () => {
  it("counts practices and summarizes match scores", () => {
    const stats = dashboardStats([{ match_score: 88 }, { match_score: 62 }, { match_score: null }]);
    expect(stats).toEqual({ practices: 3, bestMatch: 88, averageMatch: 75 });
  });

  it("has no scores when nothing is assessed", () => {
    expect(dashboardStats([])).toEqual({ practices: 0, bestMatch: null, averageMatch: null });
  });
});

describe("statusStyle", () => {
  it("gives each practice status its own label and color", () => {
    expect(statusStyle("draft").label).toBe("Draft");
    expect(statusStyle("in_progress").label).toBe("In progress");
    expect(statusStyle("completed").label).toBe("Completed");
    expect(new Set(["draft", "in_progress", "completed"].map((s) => statusStyle(s).className)).size).toBe(3);
    expect(statusStyle("something_else").label).toBe("Something else");
  });
});

describe("createStep", () => {
  it("moves from upload to review to practice", () => {
    expect(createStep({ analysis: null, questions: [] })).toBe(1);
    expect(createStep({ analysis: { score: 80 }, questions: [] })).toBe(2);
    expect(createStep({ analysis: { score: 80 }, questions: [{ text: "Q?" }] })).toBe(3);
  });
});
