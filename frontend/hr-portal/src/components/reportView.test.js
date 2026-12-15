import { describe, expect, it } from "vitest";

import { nextSteps, roundTone, rubricBars, topItems } from "./reportView";

describe("roundTone", () => {
  it("gives a short verdict for the round score", () => {
    expect(roundTone(82).label).toBe("Strong round");
    expect(roundTone(60).label).toBe("Good start");
    expect(roundTone(18).label).toBe("Needs work");
    expect(roundTone(null).label).toBe("Not scored");
  });
});

describe("topItems", () => {
  it("keeps the first few non-empty items and counts the rest", () => {
    expect(topItems(["a", "", "b", "c", "d"], 2)).toEqual({ shown: ["a", "b"], hidden: ["c", "d"] });
    expect(topItems(undefined, 3)).toEqual({ shown: [], hidden: [] });
  });
});

describe("nextSteps", () => {
  it("merges practice areas and the action plan without repeats", () => {
    const report = {
      growth_areas: ["Answer the technical question directly", "Use STAR"],
      next_steps: ["use star", "Practice tenant isolation walkthroughs", "Record yourself"],
    };
    expect(nextSteps(report)).toEqual([
      "Answer the technical question directly",
      "Use STAR",
      "Practice tenant isolation walkthroughs",
    ]);
  });
});

describe("rubricBars", () => {
  it("lists the four dimensions with clamped scores and skips missing ones", () => {
    const bars = rubricBars({
      relevance: { score: 1, feedback: "Skipped the question." },
      evidence: { score: 14, feedback: "" },
      clarity: { score: 5 },
    });
    expect(bars).toEqual([
      { key: "relevance", label: "Relevance", score: 1, feedback: "Skipped the question." },
      { key: "evidence", label: "Evidence", score: 10, feedback: "" },
      { key: "clarity", label: "Clarity", score: 5, feedback: "" },
    ]);
    expect(rubricBars(null)).toEqual([]);
  });
});
