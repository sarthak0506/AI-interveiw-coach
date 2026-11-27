import unittest

from app.live.interviewer import (
    TOOLS,
    build_system_prompt,
    follow_up_limit_note,
    handle_end_interview,
    handle_next_question,
    idle_note,
    note_bot_turn,
    rejoin_note,
    time_up_note,
)
from app.live.state import LiveState


def make_state(questions=("Tell me about RAG.", "Why this team?")):
    return LiveState(attempt_id=1, session_id=1, user_id=1, questions=list(questions))


class InterviewerTests(unittest.TestCase):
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
        self.assertEqual(handle_next_question(state), {"question_number": 2, "question": "Why this team?"})
        self.assertEqual((state.question_index, state.follow_ups, state.idle_checkins), (1, 0, 0))
        self.assertEqual(handle_next_question(state), {"no_more_questions": True})
        self.assertEqual(state.question_index, 1)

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
        handle_next_question(state)
        self.assertIn("question 2: Why this team?", rejoin_note(state))
        self.assertIn("call end_interview", time_up_note())


if __name__ == "__main__":
    unittest.main()
