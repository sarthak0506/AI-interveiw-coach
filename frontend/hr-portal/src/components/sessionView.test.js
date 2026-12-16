import { describe, expect, it } from "vitest";

import { ROUNDS, createStep, dashboardStats, moveItem, roundInfo, roleTitle, statusStyle } from "./sessionView";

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

describe("rounds", () => {
  it("offers the four rounds with their question counts", () => {
    expect(ROUNDS.map((round) => [round.key, round.questions])).toEqual([
      ["screening", 5], ["hr", 5], ["technical", 6], ["full", 8],
    ]);
    expect(roundInfo("hr").label).toBe("HR round");
    expect(roundInfo(null)).toBeNull();
  });
});

describe("moveItem", () => {
  it("moves a question up or down and ignores moves past the ends", () => {
    const list = ["a", "b", "c"];
    expect(moveItem(list, 2, -1)).toEqual(["a", "c", "b"]);
    expect(moveItem(list, 0, 1)).toEqual(["b", "a", "c"]);
    expect(moveItem(list, 0, -1)).toBe(list);
    expect(moveItem(list, 2, 1)).toBe(list);
    expect(list).toEqual(["a", "b", "c"]);
  });
});
