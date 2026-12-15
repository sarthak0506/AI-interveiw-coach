import unittest

from app.live.integrity import FrameObservation, IncidentTracker


def obs(face=1, persons=1, phone=0.0, away=False):
    return FrameObservation(face_count=face, person_count=persons, phone_conf=phone, looking_away=away)


def steps(start, stop, step=0.5):
    t = start
    while t < stop - 1e-9:
        yield round(t, 2)
        t += step


class IncidentTrackerTests(unittest.TestCase):
    def setUp(self):
        self.tracker = IncidentTracker()

    def feed(self, times, make):
        events = []
        for t in times:
            for event in self.tracker.observe(t, make(t)):
                events.append((t, event))
        return events

    def test_short_glance_not_counted(self):
        self.feed(steps(0, 3.0), lambda t: obs(away=True))
        self.feed([3.0, 3.5, 4.0], lambda t: obs(away=False))
        self.assertEqual(self.tracker.counts.get("looking_away", 0), 0)

    def test_long_look_counts_once(self):
        events = self.feed(steps(0, 10.5), lambda t: obs(away=True))
        self.assertEqual(len(events), 1)
        t, event = events[0]
        self.assertEqual(t, 3.0)
        self.assertEqual(event.incident, "looking_away")
        self.assertEqual(event.message, "Please keep your eyes on the screen.")
        self.assertFalse(event.speak)
        self.assertEqual(self.tracker.counts["looking_away"], 1)

    def test_episode_closes_and_reopens(self):
        self.feed(steps(0, 12), lambda t: obs(away=t < 5 or t >= 8))
        self.assertEqual(self.tracker.counts["looking_away"], 2)
        first = self.tracker.incidents[0]
        self.assertAlmostEqual(first.duration, 5.0, delta=0.5)

    def test_phone_needs_two_of_three(self):
        confs = [0.9, 0.1, 0.1, 0.9, 0.8]
        events = self.feed([0, 0.5, 1.0, 1.5, 2.0], lambda t: obs(phone=confs[int(t * 2)]))
        self.assertEqual(len(events), 1)
        t, event = events[0]
        self.assertEqual(t, 2.0)
        self.assertEqual(event.incident, "phone_detected")
        self.assertEqual(event.message, "Phone detected — please put it away.")
        self.assertTrue(event.speak)

    def test_phone_is_detected_at_webcam_friendly_confidence(self):
        events = self.feed([0.0, 0.5], lambda _t: obs(phone=0.35))
        self.assertEqual([event.incident for _, event in events], ["phone_detected"])

    def test_nudge_cooldown(self):
        def phone_at(t):
            return obs(phone=0.9 if t in (0, 0.5, 30.0, 30.5, 70.5, 71.0) else 0.0)

        events = self.feed(steps(0, 72), phone_at)
        spoken = [(t, e.speak) for t, e in events if e.incident == "phone_detected"]
        self.assertEqual(spoken, [(0.5, True), (30.5, False), (71.0, True)])

    def test_no_face_and_multi_people(self):
        events = self.feed(steps(0, 4.0), lambda t: obs(face=0, persons=0))
        self.assertEqual([e.incident for _, e in events], ["no_face"])
        self.assertEqual(events[0][1].message, "We can't see your face.")

        other = IncidentTracker()
        found = []
        for t in steps(0, 3.0):
            found += other.observe(t, obs(face=2, persons=2))
        self.assertEqual([e.incident for e in found], ["multiple_people"])
        self.assertEqual(found[0].message, "Another person is visible.")
        self.assertTrue(found[0].speak)

    def test_client_signals_and_left_call(self):
        events = self.tracker.client_signal(5.0, "tab_switch", True)
        self.assertEqual([e.message for e in events], ["You left the interview window."])
        self.assertEqual(self.tracker.client_signal(8.0, "tab_switch", False), [])
        self.assertAlmostEqual(self.tracker.incidents[0].duration, 3.0)

        camera = self.tracker.client_signal(9.0, "camera_off", True)
        self.assertEqual(camera[0].message, "Your camera is off.")

        left = self.tracker.record_left_call(10.0)
        self.assertEqual(left.message, "You left the call.")
        self.assertEqual(self.tracker.counts["left_call"], 1)
        self.assertFalse(left.speak)

    def test_json_round_trip(self):
        self.feed(steps(0, 4.0), lambda t: obs(face=0))
        self.tracker.record_left_call(5.0)
        restored = IncidentTracker.from_json(self.tracker.to_json())
        self.assertEqual(restored.counts, self.tracker.counts)
        self.assertEqual(restored.to_json(), self.tracker.to_json())


if __name__ == "__main__":
    unittest.main()
