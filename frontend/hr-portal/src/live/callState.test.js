import { describe, expect, it } from "vitest";

import { callReducer, initialCallState } from "./callState";

const run = (actions, state = initialCallState) => actions.reduce(callReducer, state);

describe("callReducer", () => {
  it("shows interim user speech as a subtitle and saves the final text once", () => {
    const speaking = run([
      { type: "user-started" },
      { type: "user-transcript", text: "I built a", final: false },
    ]);
    expect(speaking.subtitle).toEqual({ speaker: "you", text: "I built a" });
    expect(speaking.transcript).toEqual([]);

    const done = run([
      { type: "user-transcript", text: "I built a RAG service.", final: true },
      { type: "user-transcript", text: "It served 2k users.", final: true },
    ], speaking);
    expect(done.transcript).toEqual([{ speaker: "you", text: "I built a RAG service. It served 2k users." }]);
  });

  it("starts a new candidate entry after the interviewer speaks", () => {
    const state = run([
      { type: "user-transcript", text: "First.", final: true },
      { type: "bot-output", text: "Why?" },
      { type: "user-transcript", text: "Because.", final: true },
    ]);
    expect(state.transcript.map((item) => item.speaker)).toEqual(["you", "interviewer", "you"]);
  });

  it("is thinking between the user stopping and the bot starting", () => {
    const stopped = run([{ type: "user-started" }, { type: "user-stopped" }]);
    expect(stopped.thinking).toBe(true);
    expect(run([{ type: "bot-started" }], stopped).thinking).toBe(false);
  });

  it("builds the interviewer subtitle word by word", () => {
    const state = run([
      { type: "bot-started" },
      { type: "bot-tts-text", text: "Hello" },
      { type: "bot-tts-text", text: "there" },
    ]);
    expect(state.subtitle).toEqual({ speaker: "interviewer", text: "Hello there" });
    expect(state.botSpeaking).toBe(true);
  });

  it("queues proctor alerts, replaces counts, and dismisses by id", () => {
    const state = run([{
      type: "server-message",
      data: { type: "proctor_alert", incident: "phone_detected", message: "Phone detected — please put it away.", counts: { phone_detected: 1 } },
    }]);
    expect(state.alerts).toHaveLength(1);
    expect(state.alerts[0].message).toBe("Phone detected — please put it away.");
    expect(state.counts).toEqual({ phone_detected: 1 });
    expect(run([{ type: "dismiss-alert", id: state.alerts[0].id }], state).alerts).toEqual([]);
  });

  it("tracks interview progress and the end of the interview", () => {
    const state = run([
      { type: "server-message", data: { type: "interview_state", question_number: 2, question_count: 6, elapsed: 75, cap: 1440, counts: { looking_away: 1 } } },
      { type: "server-message", data: { type: "interview_ended", reason: "completed" } },
    ]);
    expect(state.progress).toEqual({ questionNumber: 2, questionCount: 6, elapsed: 75, cap: 1440 });
    expect(state.counts).toEqual({ looking_away: 1 });
    expect(state.ended).toBe("completed");
  });
});
