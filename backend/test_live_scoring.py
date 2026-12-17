import asyncio
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.live import bot
from app.live.scoring import group_answers, score_live_attempt, stuck_attempt_ids
from app.live.state import TranscriptEntry
from app.models import LiveInterview, PracticeAnswer
from live_test_utils import add_attempt, make_db, seed_session

RUBRIC = {name: {"score": 8, "feedback": "Good."} for name in ("relevance", "evidence", "structure", "clarity")}
FEEDBACK = {"score": 80, "rubric": RUBRIC, "strengths": ["Clear"], "improvements": ["Add metrics"],
            "example_answer": "", "delivery_tip": ""}
SUMMARY = {"score": 80, "rubric": RUBRIC, "summary": "Solid round.", "strengths": [], "growth_areas": [],
           "next_steps": [], "practice_prompt": ""}


def entry(speaker, text, q, t=0.0):
    return TranscriptEntry(speaker=speaker, text=text, t=t, q=q)


def fake_coach(summary=SUMMARY):
    coach = MagicMock()
    coach.evaluate_answer = AsyncMock(return_value=FEEDBACK)
    if isinstance(summary, Exception):
        coach.summarize_attempt = AsyncMock(side_effect=summary)
    else:
        coach.summarize_attempt = AsyncMock(return_value=summary)
    return coach


class GroupAnswersTests(unittest.TestCase):
    def test_group_answers_with_follow_up(self):
        transcript = [
            entry("bot", "Q1?", 0), entry("candidate", "A", 0), entry("bot", "Why?", 0),
            entry("candidate", "B", 0), entry("bot", "Q2?", 1), entry("candidate", "C", 1),
        ]
        self.assertEqual(group_answers(transcript, ["First", "Second"]), [
            {"index": 0, "question": "First", "answer": "A\n\nFollow-up: Why?\nAnswer: B"},
            {"index": 1, "question": "Second", "answer": "C"},
        ])

    def test_unanswered_questions_skipped(self):
        transcript = [entry("bot", "Q1?", 0), entry("candidate", "A", 0), entry("bot", "Q2?", 1)]
        groups = group_answers(transcript, ["First", "Second", "Third"])
        self.assertEqual([g["index"] for g in groups], [0])

    def test_trailing_bot_line_is_not_a_follow_up(self):
        transcript = [entry("bot", "Q1?", 0), entry("candidate", "A", 0), entry("bot", "Thanks.", 0)]
        self.assertEqual(group_answers(transcript, ["First"])[0]["answer"], "A")


class ScoreLiveAttemptTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = make_db()()
        self.addCleanup(self.db.close)
        _, self.session = seed_session(self.db, questions=("First", "Second"))
        self.attempt = add_attempt(self.db, self.session)
        self.integrity = {"counts": {"looking_away": 2}, "incidents": []}

    def add_live(self, transcript):
        self.db.add(LiveInterview(
            attempt_id=self.attempt.id, status="ended", ended_reason="completed",
            transcript_json=json.dumps([e.__dict__ for e in transcript]),
            integrity_json=json.dumps(self.integrity),
        ))
        self.db.commit()

    def report(self):
        self.db.refresh(self.attempt)
        return json.loads(self.attempt.report_json)

    async def test_stuck_attempts_found(self):
        self.attempt.status = "scoring"
        self.add_live([])
        ended_unscored = add_attempt(self.db, self.session, status="in_progress", number=2)
        self.db.add(LiveInterview(attempt_id=ended_unscored.id, status="ended"))
        still_live = add_attempt(self.db, self.session, status="in_progress", number=3)
        self.db.add(LiveInterview(attempt_id=still_live.id, status="waiting_rejoin"))
        add_attempt(self.db, self.session, status="in_progress", number=4)  # typed round
        self.db.commit()

        self.assertEqual(sorted(stuck_attempt_ids(self.db)), sorted([self.attempt.id, ended_unscored.id]))

    async def test_zero_answers_no_llm_call(self):
        self.add_live([entry("bot", "Hello, first question?", 0)])
        coach = fake_coach()

        await score_live_attempt(self.db, self.attempt.id, coach)

        report = self.report()
        self.assertEqual(self.attempt.status, "completed")
        self.assertIsNone(self.attempt.score)
        self.assertEqual(report["summary"], "No answers were recorded in this interview.")
        self.assertEqual(report["integrity"], self.integrity)
        coach.evaluate_answer.assert_not_awaited()
        coach.summarize_attempt.assert_not_awaited()

    async def test_scores_saved(self):
        self.add_live([
            entry("bot", "First?", 0), entry("candidate", "A", 0),
            entry("bot", "Second?", 1), entry("candidate", "C", 1),
        ])

        await score_live_attempt(self.db, self.attempt.id, fake_coach())

        self.assertEqual(self.db.query(PracticeAnswer).filter_by(attempt_id=self.attempt.id).count(), 2)
        self.assertEqual(self.attempt.score, 80)
        self.assertEqual(self.attempt.status, "completed")
        self.assertIsNotNone(self.attempt.completed_at)
        self.assertEqual(self.report()["integrity"]["counts"], {"looking_away": 2})

    async def test_summary_failure_uses_fallback(self):
        self.add_live([entry("bot", "First?", 0), entry("candidate", "A", 0)])

        await score_live_attempt(self.db, self.attempt.id, fake_coach(summary=RuntimeError("down")))

        report = self.report()
        self.assertIn("rubric", report)
        self.assertEqual(report["rubric"]["evidence"]["score"], 8)
        self.assertEqual(self.attempt.score, 80)

    async def test_completed_attempt_is_not_scored_again(self):
        self.add_live([entry("bot", "First?", 0), entry("candidate", "A", 0)])
        await score_live_attempt(self.db, self.attempt.id, fake_coach())
        report = self.attempt.report_json
        late = fake_coach()

        await score_live_attempt(self.db, self.attempt.id, late)

        late.evaluate_answer.assert_not_awaited()
        self.assertEqual(self.attempt.status, "completed")
        self.assertEqual(self.attempt.report_json, report)

    async def test_answer_scoring_failure_still_completes(self):
        self.add_live([entry("bot", "First?", 0), entry("candidate", "A", 0)])
        coach = fake_coach()
        coach.evaluate_answer = AsyncMock(side_effect=RuntimeError("LLM down"))

        with self.assertLogs("app.live.scoring", level="ERROR"):
            await score_live_attempt(self.db, self.attempt.id, coach)

        report = self.report()
        self.assertEqual(self.attempt.status, "completed")
        self.assertIsNone(self.attempt.score)
        self.assertIn("could not be scored", report["summary"])
        self.assertEqual(report["integrity"], self.integrity)


if __name__ == "__main__":
    unittest.main()


class ScheduleScoringTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.release = asyncio.Event()

        async def fake_score(db, attempt_id):
            self.calls.append(attempt_id)
            await self.release.wait()

        for target in (
            patch.object(bot, "score_live_attempt", fake_score),
            patch.object(bot, "SessionLocal", MagicMock()),
            patch.object(bot, "_scoring_started", set()),
        ):
            target.start()
            self.addCleanup(target.stop)

    async def settle(self):
        for _ in range(5):
            await asyncio.sleep(0)

    async def test_duplicate_request_while_scoring_is_ignored(self):
        bot.schedule_scoring(4)
        bot.schedule_scoring(4)
        await self.settle()

        self.assertEqual(self.calls, [4])
        self.release.set()
        await self.settle()

    async def test_reused_attempt_id_is_scored_again(self):
        # SQLite reuses the highest id after rows are deleted, so a new
        # interview can get the id of one that was scored earlier.
        self.release.set()
        bot.schedule_scoring(4)
        await self.settle()
        bot.schedule_scoring(4)
        await self.settle()

        self.assertEqual(self.calls, [4, 4])
