import time
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.deps import get_current_user, get_db
from app.live import state as live_state
from app.live.interviewer import FIRST_QUESTION
from app.live.state import mark_disconnected
from app.main import app
from app.models import LiveInterview, PracticeAttempt
from live_test_utils import add_attempt, make_db, seed_session

ANSWER = {"sdp": "answer-sdp", "type": "answer", "pc_id": "p1"}
OFFER = {"sdp": "offer-sdp", "type": "offer"}


class LiveRouterTests(unittest.TestCase):
    def setUp(self):
        live_state.registry.clear()
        self.addCleanup(live_state.registry.clear)
        self.db = make_db()()
        self.addCleanup(self.db.close)
        self.user, self.session = seed_session(self.db)
        _, self.other_session = seed_session(self.db, email="other@example.com")
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.addCleanup(app.dependency_overrides.clear)
        for target, mock in (
            ("app.routers.live.request_handler.handle_web_request", AsyncMock(return_value=ANSWER)),
            ("app.routers.live.run_live_bot", AsyncMock()),
            ("app.routers.live.schedule_scoring", lambda attempt_id: None),
        ):
            patcher = patch(target, mock)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(app)

    def offer(self, session_id=None, body=OFFER):
        return self.client.post(f"/live/sessions/{session_id or self.session.id}/offer", json=body)


    def test_offer_requires_owned_session(self):
        self.assertEqual(self.offer(self.other_session.id).status_code, 404)

    def test_offer_creates_attempt_and_state(self):
        response = self.offer()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), ANSWER)
        attempt = self.db.query(PracticeAttempt).filter_by(session_id=self.session.id).one()
        self.assertIsNotNone(self.db.get(LiveInterview, attempt.id))
        state = live_state.registry[attempt.id]
        self.assertEqual(state.questions, [FIRST_QUESTION, *[q.text for q in self.session.questions]])
        self.assertEqual(state.messages[0]["role"], "system")

    def test_second_tab_rejected(self):
        self.offer()
        response = self.offer()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"], "This interview is already open in another tab.")


    def test_other_session_running_does_not_block_this_interview(self):
        self.offer()
        live_state.registry[next(iter(live_state.registry))].session_id = 999
        response = self.offer()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.db.query(PracticeAttempt).filter_by(session_id=self.session.id).count(), 2)
        self.assertEqual(self.db.query(PracticeAttempt).count(), 2)

    def test_rejoin_reuses_attempt(self):
        self.offer()
        state = next(iter(live_state.registry.values()))
        mark_disconnected(state, time.monotonic())

        response = self.offer()

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.db.query(PracticeAttempt).filter_by(session_id=self.session.id).count(), 1)
        self.assertEqual(state.status, "live")

    def test_failed_signalling_allows_retry(self):
        with patch("app.routers.live.request_handler.handle_web_request", AsyncMock(side_effect=RuntimeError("ICE"))):
            with self.assertRaises(RuntimeError):
                self.offer()
        state = next(iter(live_state.registry.values()))
        self.assertEqual(state.status, "waiting_rejoin")

        response = self.offer()

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.db.query(PracticeAttempt).filter_by(session_id=self.session.id).count(), 1)

    def test_typed_attempt_abandoned(self):
        typed = add_attempt(self.db, self.session, status="in_progress")
        self.offer()
        self.db.refresh(typed)
        self.assertEqual(typed.status, "abandoned")

    def test_no_questions_rejected(self):
        for question in self.session.questions:
            self.db.delete(question)
        self.db.commit()
        self.assertEqual(self.offer().status_code, 400)

    def test_end_sets_reason(self):
        self.offer()
        state = next(iter(live_state.registry.values()))
        with patch("app.routers.live.end_live", AsyncMock()) as end_live:
            response = self.client.post(f"/live/sessions/{self.session.id}/end")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(state.ended_reason, "ended_by_student")
        end_live.assert_awaited_once_with(state)

    def test_end_without_interview_is_404(self):
        self.assertEqual(self.client.post(f"/live/sessions/{self.session.id}/end").status_code, 404)

    def test_integrity_signals_are_reported_and_persisted_over_http(self):
        self.offer()
        state = next(iter(live_state.registry.values()))
        response = self.client.post(f"/live/sessions/{self.session.id}/integrity", json={
            "kind": "tab_switch", "active": True,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["counts"]["tab_switch"], 1)
        self.assertEqual(response.json()["alert"]["type"], "proctor_alert")
        self.db.refresh(self.db.get(LiveInterview, state.attempt_id))
        row = self.db.get(LiveInterview, state.attempt_id)
        self.assertIn('"tab_switch": 1', row.integrity_json)

    def test_media_status_reports_missing_server_camera_frames(self):
        self.offer()
        response = self.client.get(f"/live/sessions/{self.session.id}/media-status")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["received"])

    def test_patch_forwards_candidates(self):
        with patch("app.routers.live.request_handler.handle_patch_request", AsyncMock()) as handle_patch:
            response = self.client.patch(f"/live/sessions/{self.session.id}/offer", json={
                "pc_id": "p1",
                "candidates": [{"candidate": "c", "sdp_mid": "0", "sdp_mline_index": 0}],
            })
        self.assertEqual(response.status_code, 200, response.text)
        sent = handle_patch.await_args.args[0]
        self.assertEqual((sent.pc_id, sent.candidates[0].candidate), ("p1", "c"))


if __name__ == "__main__":
    unittest.main()
