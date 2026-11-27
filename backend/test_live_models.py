import unittest

from fastapi.testclient import TestClient

from app.deps import get_current_user, get_db
from app.main import app
from app.models import LiveInterview
from app.routers.interview import _attempt_result
from live_test_utils import add_attempt, make_db, seed_session


class LiveModelTests(unittest.TestCase):
    def setUp(self):
        self.Session = make_db()
        self.db = self.Session()
        self.user, self.session = seed_session(self.db)
        self.addCleanup(self.db.close)

    def _client(self):
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.addCleanup(app.dependency_overrides.clear)
        return TestClient(app)

    def test_attempt_result_includes_live_block(self):
        live_attempt = add_attempt(self.db, self.session, number=1)
        self.db.add(LiveInterview(
            attempt_id=live_attempt.id,
            status="live",
            transcript_json='[{"speaker":"bot","text":"Hi","t":0.5,"q":0}]',
        ))
        typed_attempt = add_attempt(self.db, self.session, number=2)
        self.db.commit()
        self.db.refresh(live_attempt)

        live = _attempt_result(live_attempt, [])["live"]
        self.assertEqual(live["transcript"][0]["text"], "Hi")
        self.assertEqual(live["status"], "live")
        self.assertIsNone(live["rejoin_deadline"])
        self.assertEqual(live["integrity"], {"counts": {}, "incidents": []})
        self.assertIsNone(_attempt_result(typed_attempt, [])["live"])

    def test_live_block_marks_naive_deadline_as_utc(self):
        from datetime import datetime
        attempt = add_attempt(self.db, self.session)
        self.db.add(LiveInterview(attempt_id=attempt.id, status="waiting_rejoin",
                                  rejoin_deadline=datetime(2026, 11, 27, 19, 30, 52)))
        self.db.commit()
        self.db.refresh(attempt)
        self.assertEqual(_attempt_result(attempt, [])["live"]["rejoin_deadline"], "2026-11-27T19:30:52+00:00")

    def test_delete_account_removes_live_rows(self):
        attempt = add_attempt(self.db, self.session)
        self.db.add(LiveInterview(attempt_id=attempt.id, status="ended"))
        self.db.commit()

        response = self._client().delete("/auth/me")

        self.assertEqual(response.status_code, 204, response.text)
        self.assertEqual(self.db.query(LiveInterview).count(), 0)

    def test_export_includes_live_block(self):
        attempt = add_attempt(self.db, self.session)
        self.db.add(LiveInterview(attempt_id=attempt.id, status="ended", ended_reason="completed"))
        self.db.commit()

        response = self._client().get("/auth/me/export")

        self.assertEqual(response.status_code, 200, response.text)
        exported = response.json()["sessions"][0]["attempts"][0]
        self.assertEqual(exported["live"]["ended_reason"], "completed")


if __name__ == "__main__":
    unittest.main()
