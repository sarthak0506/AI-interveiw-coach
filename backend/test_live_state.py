import json
import unittest

from app.live import state as live_state
from app.live.state import (
    LiveState,
    TranscriptEntry,
    can_rejoin,
    elapsed,
    end_orphaned_rows,
    end_state,
    expired_states,
    mark_connected,
    mark_disconnected,
    persist,
    time_cap,
)
from app.models import LiveInterview
from live_test_utils import add_attempt, make_db, seed_session


def new_state(questions=("Q1", "Q2", "Q3", "Q4", "Q5", "Q6"), attempt_id=1):
    state = LiveState(attempt_id=attempt_id, session_id=1, user_id=1, questions=list(questions))
    live_state.registry[attempt_id] = state
    return state


class LiveStateTests(unittest.TestCase):
    def setUp(self):
        live_state.registry.clear()
        self.addCleanup(live_state.registry.clear)

    def test_clock_pauses_while_disconnected(self):
        state = new_state()
        mark_connected(state, 0)
        mark_disconnected(state, 100)
        mark_connected(state, 160)
        self.assertEqual(elapsed(state, 200), 140)

    def test_rejoin_window(self):
        state = new_state()
        mark_connected(state, 0)
        mark_disconnected(state, 100)
        self.assertEqual(state.status, "waiting_rejoin")
        self.assertTrue(can_rejoin(state, 219))
        self.assertFalse(can_rejoin(state, 221))
        self.assertEqual(expired_states(221), [state])
        self.assertEqual(expired_states(150), [])

    def test_disconnect_records_one_left_call(self):
        state = new_state()
        mark_connected(state, 0)
        event = mark_disconnected(state, 30)
        self.assertEqual(event.message, "You left the call.")
        self.assertEqual(state.tracker.counts["left_call"], 1)
        self.assertEqual(state.pending_alerts, [event])

    def test_disconnect_after_end_is_final(self):
        state = new_state()
        mark_connected(state, 0)
        state.ended_reason = "ended_by_student"
        self.assertIsNone(mark_disconnected(state, 30))
        self.assertEqual(state.status, "ended")
        self.assertNotIn("left_call", state.tracker.counts)

    def test_end_state_keeps_first_reason(self):
        state = new_state()
        mark_connected(state, 0)
        state.ended_reason = "completed"
        end_state(state, "disconnected", 50)
        self.assertEqual((state.status, state.ended_reason), ("ended", "completed"))
        self.assertEqual(elapsed(state, 80), 50)

    def test_time_cap(self):
        self.assertEqual(time_cap(new_state()), 1440)
        self.assertEqual(time_cap(new_state(questions=[f"Q{i}" for i in range(10)], attempt_id=2)), 1800)

    def test_persist_and_orphans(self):
        Session = make_db()
        db = Session()
        self.addCleanup(db.close)
        _, session = seed_session(db)
        attempt = add_attempt(db, session)
        state = new_state(attempt_id=attempt.id)
        mark_connected(state, 0)
        state.transcript.append(TranscriptEntry(speaker="bot", text="Hello", t=0.5, q=0))

        persist(db, state, now=12)

        row = db.get(LiveInterview, attempt.id)
        self.assertEqual(json.loads(row.transcript_json)[0]["q"], 0)
        self.assertEqual(row.status, "live")
        self.assertEqual(row.active_seconds, 12)
        self.assertEqual(end_orphaned_rows(db), [attempt.id])
        db.refresh(row)
        self.assertEqual((row.status, row.ended_reason), ("ended", "disconnected"))
        self.assertIsNotNone(row.ended_at)


if __name__ == "__main__":
    unittest.main()
