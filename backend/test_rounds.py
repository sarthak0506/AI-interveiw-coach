import json
import unittest

from fastapi.testclient import TestClient

from app.agents.coach import INTRO_QUESTION, InterviewCoach
from app.deps import get_current_user, get_db
from app.live.interviewer import FIRST_QUESTION, build_live_questions, build_system_prompt
from app.main import app
from live_test_utils import make_db, seed_session


class FakeLLM:
    def __init__(self, questions):
        self.questions = questions
        self.prompts = []

    async def generate(self, system_prompt, conversation_history, response_format="text"):
        self.prompts.append(system_prompt)
        return json.dumps({"score": 80, "summary": "s", "strengths": [], "gaps": [], "study_plan": [],
                           "skills": [], "questions": self.questions})


def many(kind, count):
    return [{"text": f"{kind} question {i}?", "type": kind} for i in range(1, count + 1)]


class RoundQuestionTests(unittest.IsolatedAsyncioTestCase):
    async def analyze(self, round_type, questions):
        llm = FakeLLM(questions)
        result = await InterviewCoach(llm).analyze_documents("AI Engineer JD", "Resume", round_type)
        return result, llm.prompts[0]

    async def test_technical_round_is_intro_plus_exactly_five_technical(self):
        # The model adds its own intro and too many questions; both are corrected.
        result, prompt = await self.analyze("technical", [{"text": "Tell me about yourself", "type": "intro"}, *many("technical", 7)])
        self.assertIn("Technical round", prompt)
        self.assertIn("exactly 5", prompt)
        self.assertEqual(result["round_type"], "technical")
        self.assertEqual(result["questions"][0], {"text": INTRO_QUESTION, "type": "intro"})
        self.assertEqual([q["type"] for q in result["questions"][1:]], ["technical"] * 5)

    async def test_hr_round_has_five_questions_starting_with_intro(self):
        result, prompt = await self.analyze("hr", many("hr", 6))
        self.assertIn("HR round", prompt)
        self.assertEqual(len(result["questions"]), 5)
        self.assertEqual(result["questions"][0]["type"], "intro")

    async def test_screening_round_has_five_questions(self):
        result, prompt = await self.analyze("screening", many("behavioral", 4))
        self.assertIn("Screening round", prompt)
        self.assertEqual(len(result["questions"]), 5)

    async def test_full_interview_is_intro_two_hr_and_five_technical(self):
        result, prompt = await self.analyze("full", [*many("hr", 2), *many("technical", 5)])
        self.assertIn("Full interview", prompt)
        self.assertEqual([q["type"] for q in result["questions"]], ["intro", "hr", "hr", *["technical"] * 5])

    async def test_unknown_round_falls_back_to_technical(self):
        result, _ = await self.analyze("unknown", many("technical", 5))
        self.assertEqual(result["round_type"], "technical")


class RoundSessionTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()()
        self.addCleanup(self.db.close)
        self.user, self.old_session = seed_session(self.db)
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)

    def test_created_session_keeps_its_round(self):
        created = self.client.post("/sessions", json={"jd_text": "AI Engineer role with Python.", "round_type": "hr"})
        self.assertEqual(created.status_code, 200, created.text)
        self.assertEqual(created.json()["round_type"], "hr")
        listed = {s["id"]: s["round_type"] for s in self.client.get("/sessions").json()}
        self.assertEqual(listed[created.json()["id"]], "hr")
        self.assertIsNone(listed[self.old_session.id])  # sessions made before rounds existed

    def test_analyze_rejects_an_unknown_round(self):
        response = self.client.post("/sessions/analyze", data={"jd_text": "x" * 50, "round_type": "boss_round"},
                                    files={"resume": ("cv.txt", "Python developer", "text/plain")})
        self.assertEqual(response.status_code, 422)


class LiveRoundTests(unittest.TestCase):
    def test_intro_is_not_asked_twice(self):
        planned = [INTRO_QUESTION, "Explain RAG."]
        self.assertEqual(build_live_questions(planned, starts_with_intro=True), planned)
        self.assertEqual(build_live_questions(["Explain RAG."]), [FIRST_QUESTION, "Explain RAG."])

    def test_interviewer_is_told_the_round(self):
        prompt = build_system_prompt("JD", "CV", ["Q1"], round_type="hr")
        self.assertIn("HR round", prompt)
        self.assertNotIn("HR round", build_system_prompt("JD", "CV", ["Q1"]))


if __name__ == "__main__":
    unittest.main()
