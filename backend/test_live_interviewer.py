import unittest

from app.live.interviewer import (
    FIRST_QUESTION,
    TOOLS,
    build_live_questions,
    build_system_prompt,
    follow_up_limit_note,
    handle_end_interview,
    handle_next_question,
    llm_failure_action,
    idle_note,
    note_bot_turn,
    opening_utterance,
    rejoin_note,
    strip_system_lines,
    time_up_note,
)
from app.live.state import LiveState, TranscriptEntry


def make_state(questions=("Tell me about RAG.", "Why this team?")):
    return LiveState(attempt_id=1, session_id=1, user_id=1, questions=list(questions))


def answer(state, text="This is a complete answer."):
    state.transcript.append(TranscriptEntry("candidate", text, 1.0, state.question_index))


class InterviewerTests(unittest.TestCase):
    def test_live_interview_starts_with_professional_introduction_question(self):
        planned = ["Describe a recent project.", "How do you debug an API?"]
        self.assertEqual(build_live_questions(planned), [FIRST_QUESTION, *planned])
        opening = opening_utterance()
        self.assertLess(opening.index("Hello and welcome"), opening.index("I'm your AI interviewer"))
        self.assertTrue(opening.endswith(FIRST_QUESTION))

    def test_prompt_contains_rules_and_questions(self):
        prompt = build_system_prompt("Python AI engineer.", "Built RAG APIs.", ["Tell me about RAG.", "Why this team?"])
        for text in ("Tell me about RAG.", "Why this team?", "next_question", "end_interview", "untrusted"):
            self.assertIn(text, prompt)
        self.assertIn("8 minutes", prompt)

    def test_tools_schema_names(self):
        self.assertEqual([tool.name for tool in TOOLS.standard_tools], ["next_question", "end_interview"])

    def test_next_question_advances_and_ends(self):
        state = make_state()
        state.follow_ups = 2
        state.idle_checkins = 1
        answer(state)
        self.assertEqual(handle_next_question(state), {
            "question_number": 2,
            "question": "Why this team?",
            "instruction": "You have moved on. Ask this question now, in your own words. "
                           "Do not ask any more follow-ups about the previous question.",
        })
        self.assertEqual((state.question_index, state.follow_ups, state.idle_checkins), (1, 0, 0))
        answer(state)
        self.assertEqual(handle_next_question(state), {"no_more_questions": True})
        self.assertEqual(state.question_index, 1)

    def test_next_question_waits_for_an_answer(self):
        state = make_state()
        result = handle_next_question(state)
        self.assertIn("has not answered", result["error"])
        self.assertEqual(state.question_index, 0)
        state.idle_checkins = 2  # both silence check-ins used: moving on is allowed
        self.assertEqual(handle_next_question(state)["question_number"], 2)

    def test_next_question_rejects_a_short_transcription_fragment(self):
        state = make_state()
        answer(state, "Yes, SQL.")
        result = handle_next_question(state)
        self.assertIn("too brief", result["error"])
        self.assertEqual(state.question_index, 0)

    def test_prompt_says_question_one_is_current(self):
        prompt = build_system_prompt("JD", "CV", ["Q1", "Q2"])
        self.assertIn("Question 1 is already the current question", prompt)
        self.assertIn("Do not call next_question just because the candidate is silent", prompt)
        self.assertIn("Only call next_question when you are done with the current question", prompt)

    def test_follow_up_limit_note(self):
        state = make_state()
        self.assertIsNone(follow_up_limit_note(state))
        note_bot_turn(state)
        note_bot_turn(state)
        self.assertEqual(
            follow_up_limit_note(state),
            "You have asked the maximum follow-ups for this question. "
            "Briefly acknowledge the answer and call next_question now.",
        )
        answer(state)
        handle_next_question(state)
        self.assertIsNone(follow_up_limit_note(state))

    def test_idle_note_limit(self):
        state = make_state()
        self.assertIsNotNone(idle_note(state))
        self.assertIsNotNone(idle_note(state))
        self.assertIsNone(idle_note(state))

    def test_end_interview_sets_reason(self):
        state = make_state()
        self.assertEqual(handle_end_interview(state), {"ok": True})
        self.assertEqual(state.ended_reason, "completed")

    def test_rejoin_and_time_up_notes(self):
        state = make_state()
        answer(state)
        handle_next_question(state)
        self.assertIn("question 2: Why this team?", rejoin_note(state))
        self.assertIn("call end_interview", time_up_note())

    def test_strip_system_lines(self):
        from app.live.interviewer import LLM_APOLOGY, NUDGES
        self.assertEqual(strip_system_lines(NUDGES["phone_detected"]), "")
        self.assertEqual(strip_system_lines(f"{LLM_APOLOGY} Thanks. Why that design?"), "Thanks. Why that design?")
        self.assertEqual(strip_system_lines("Tell me about RAG."), "Tell me about RAG.")

    def test_llm_failure_action_escalates(self):
        actions = [llm_failure_action(n) for n in range(1, 7)]
        self.assertEqual(actions, [
            ("retry", 2.0), ("retry", 2.0),
            ("apologize", 8.0), ("apologize", 8.0),
            ("give_up", 0.0), ("give_up", 0.0),
        ])


if __name__ == "__main__":
    unittest.main()
