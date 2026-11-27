import unittest


class PipecatImportTests(unittest.TestCase):
    def test_pipecat_pieces_import(self):
        from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
        from pipecat.audio.vad.silero import SileroVADAnalyzer
        from pipecat.pipeline.service_switcher import (
            ServiceSwitcher,
            ServiceSwitcherStrategyFailover,
        )
        from pipecat.services.google.llm import GoogleLLMService
        from pipecat.services.piper.tts import PiperTTSService
        from pipecat.services.sarvam.stt import SarvamSTTService
        from pipecat.services.sarvam.tts import SarvamTTSService
        from pipecat.services.whisper.stt import WhisperSTTService
        from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequestHandler
        from mediapipe.tasks.python.vision import FaceLandmarker

        for item in (
            LocalSmartTurnAnalyzerV3, SileroVADAnalyzer, ServiceSwitcher,
            ServiceSwitcherStrategyFailover, GoogleLLMService, PiperTTSService,
            SarvamSTTService, SarvamTTSService, WhisperSTTService,
            SmallWebRTCRequestHandler, FaceLandmarker,
        ):
            self.assertTrue(callable(item))


class VisionModelTests(unittest.TestCase):
    def test_yolo_model_loads(self):
        import onnxruntime

        from prepare_vision import yolo_path

        import numpy as np

        session = onnxruntime.InferenceSession(str(yolo_path()), providers=["CPUExecutionProvider"])
        inputs = session.get_inputs()
        self.assertEqual(len(inputs), 1)
        # The official export has dynamic axes, so prove the shape with a real run.
        output = session.run(None, {inputs[0].name: np.zeros((1, 3, 640, 640), np.float32)})[0]
        self.assertEqual(output.shape, (1, 84, 8400))
        names = session.get_modelmeta().custom_metadata_map["names"]
        self.assertIn("67: 'cell phone'", names)
        self.assertIn("0: 'person'", names)

    def test_face_landmarker_loads(self):
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions

        from prepare_vision import face_landmarker_path

        options = FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(face_landmarker_path())),
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
            num_faces=2,
        )
        with FaceLandmarker.create_from_options(options) as landmarker:
            self.assertIsNotNone(landmarker)


if __name__ == "__main__":
    unittest.main()
