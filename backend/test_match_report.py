import json
import unittest

from fastapi.testclient import TestClient

from app.agents.coach import InterviewCoach, normalize_skills
from app.deps import get_current_user, get_db
from app.main import app
from live_test_utils import make_db, seed_session

SKILLS = [
    {"name": " Python ", "status": "matched", "evidence": "Built FastAPI services."},
    {"name": "SQL", "status": "partial", "evidence": "Listed, no project shown."},
    {"name": "MLOps", "status": "missing", "evidence": ""},
    {"name": "Kubernetes", "status": "expert"},          # unknown status: dropped
    "Git",                                               # not an object: dropped
    {"name": "", "status": "matched"},                   # no name: dropped
]


class FakeLLM:
    def __init__(self, response):
        self.response = response
        self.prompts = []

    async def generate(self, system_prompt, conversation_history, response_format="text"):
        self.prompts.append(system_prompt)
        return json.dumps(self.response)


class NormalizeSkillsTests(unittest.TestCase):
    def test_keeps_valid_skills_and_drops_the_rest(self):
        self.assertEqual(normalize_skills(SKILLS), [
            {"name": "Python", "status": "matched", "evidence": "Built FastAPI services."},
            {"name": "SQL", "status": "partial", "evidence": "Listed, no project shown."},
            {"name": "MLOps", "status": "missing", "evidence": ""},
        ])

    def test_caps_the_list_and_handles_missing_data(self):
        many = [{"name": f"Skill {i}", "status": "matched"} for i in range(20)]
        self.assertEqual(len(normalize_skills(many)), 12)
        self.assertEqual(normalize_skills(None), [])


class AnalyzeDocumentsSkillsTests(unittest.IsolatedAsyncioTestCase):
    async def test_analysis_asks_for_and_returns_skill_coverage(self):
        llm = FakeLLM({
            "score": 88, "summary": "Strong match.", "strengths": ["RAG"], "gaps": ["MLOps"],
            "study_plan": ["CI/CD"], "skills": SKILLS,
            "questions": [{"text": "Walk me through your RAG system.", "type": "technical"}],
        })

        result = await InterviewCoach(llm).analyze_documents("AI Engineer JD", "Resume")

        self.assertIn('"skills"', llm.prompts[0])
        self.assertEqual([s["name"] for s in result["skills"]], ["Python", "SQL", "MLOps"])


class SaveSessionSkillsTests(unittest.TestCase):
    def test_created_session_keeps_cleaned_skills(self):
        db = make_db()()
        self.addCleanup(db.close)
        user, _ = seed_session(db)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_current_user] = lambda: user
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app)

        created = client.post("/sessions", json={
            "jd_text": "AI Engineer building RAG systems with Python and FastAPI.",
            "assessment": {"score": 88, "summary": "Strong match.", "strengths": [], "gaps": [],
                           "study_plan": [], "skills": SKILLS},
        })
        self.assertEqual(created.status_code, 200, created.text)

        report = client.get(f"/interview/sessions/{created.json()['id']}").json()["match_report"]
        self.assertEqual([s["status"] for s in report["skills"]], ["matched", "partial", "missing"])



class ConciseTextTests(unittest.IsolatedAsyncioTestCase):
    """The report must stay short: every coaching prompt sets word and item limits."""

    async def test_all_coaching_prompts_ask_for_short_items(self):
        rubric = {name: {"score": 5, "feedback": "ok"} for name in ("relevance", "evidence", "structure", "clarity")}
        llm = FakeLLM(None)
        responses = iter([
            {"score": 70, "summary": "s", "strengths": [], "gaps": [], "study_plan": [], "skills": [],
             "questions": [{"text": "Q?", "type": "technical"}]},
            {"rubric": rubric, "strengths": [], "improvements": [], "example_answer": "", "delivery_tip": ""},
            {"summary": "s", "strengths": [], "growth_areas": [], "next_steps": [], "practice_prompt": ""},
        ])

        async def generate(system_prompt, conversation_history, response_format="text"):
            llm.prompts.append(system_prompt)
            return json.dumps(next(responses))

        llm.generate = generate
        coach = InterviewCoach(llm)
        await coach.analyze_documents("JD", "CV")
        await coach.evaluate_answer("JD", "CV", "Q?", "A")
        await coach.summarize_attempt("JD", [])

        self.assertEqual(len(llm.prompts), 3)
        for prompt in llm.prompts:
            self.assertIn("under 14 words", prompt)
            self.assertIn("at most 3", prompt)


if __name__ == "__main__":
    unittest.main()
