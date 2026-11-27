import math
import unittest

import numpy as np

from app.live.vision import VisionAnalyzer, head_pose_degrees, parse_yolo_output

PHONE_ROW = 4 + 67
PERSON_ROW = 4 + 0


def yolo_output(entries):
    """entries: list of (anchor, (cx, cy, w, h), row, score)."""
    output = np.zeros((1, 84, 8400), np.float32)
    for anchor, box, row, score in entries:
        output[0, 0:4, anchor] = box
        output[0, row, anchor] = score
    return output


class ParseYoloTests(unittest.TestCase):
    def test_parse_yolo_phone_and_people(self):
        output = yolo_output([
            (0, (100, 100, 50, 80), PHONE_ROW, 0.8),
            (1, (300, 300, 100, 200), PERSON_ROW, 0.9),
            (2, (500, 300, 100, 200), PERSON_ROW, 0.9),
        ])
        phone, people = parse_yolo_output(output, conf=0.5)
        self.assertAlmostEqual(phone, 0.8, places=5)
        self.assertEqual(people, 2)

    def test_parse_yolo_nms_merges_duplicates(self):
        output = yolo_output([
            (1, (300, 300, 100, 200), PERSON_ROW, 0.9),
            (2, (302, 301, 100, 200), PERSON_ROW, 0.85),
        ])
        self.assertEqual(parse_yolo_output(output, conf=0.5)[1], 1)

    def test_low_confidence_people_ignored(self):
        output = yolo_output([(1, (300, 300, 100, 200), PERSON_ROW, 0.3)])
        self.assertEqual(parse_yolo_output(output, conf=0.5), (0.0, 0))


class HeadPoseTests(unittest.TestCase):
    def test_head_pose_yaw(self):
        angle = math.radians(30)
        matrix = np.eye(4)
        matrix[:3, :3] = [
            [math.cos(angle), 0, math.sin(angle)],
            [0, 1, 0],
            [-math.sin(angle), 0, math.cos(angle)],
        ]
        yaw, pitch = head_pose_degrees(matrix)
        self.assertLess(abs(yaw - 30), 1)
        self.assertLess(abs(pitch), 1)

    def test_head_pose_pitch(self):
        angle = math.radians(-25)
        matrix = np.eye(4)
        matrix[:3, :3] = [
            [1, 0, 0],
            [0, math.cos(angle), -math.sin(angle)],
            [0, math.sin(angle), math.cos(angle)],
        ]
        yaw, pitch = head_pose_degrees(matrix)
        self.assertLess(abs(yaw), 1)
        self.assertLess(abs(pitch + 25), 1)


class AnalyzerTests(unittest.TestCase):
    def test_blank_frame_has_no_face(self):
        analyzer = VisionAnalyzer()
        self.addCleanup(analyzer.close)
        observation = analyzer.analyze(np.zeros((480, 640, 3), np.uint8))
        self.assertEqual(observation.face_count, 0)
        self.assertEqual(observation.person_count, 0)
        self.assertLess(observation.phone_conf, 0.5)
        self.assertFalse(observation.looking_away)


if __name__ == "__main__":
    unittest.main()
