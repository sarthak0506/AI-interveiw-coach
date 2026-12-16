import base64
import json
import unittest
from unittest.mock import AsyncMock, patch
import httpx
from fastapi.testclient import TestClient
from app.main import app
from app.deps import get_current_user, get_db
from app.config import settings
from app.agents.stt import SarvamSTT, FallbackSTT, get_stt
from app.agents.tts import SarvamTTS, FallbackTTS, get_tts
from app.agents.local_speech import LocalSTT, LocalTTS
from app.schemas import SessionCreate

class GenerationTests(unittest.TestCase):
    def test_pasted_and_uploaded_jd(self):
        app.dependency_overrides[get_current_user] = lambda: object()
        app.dependency_overrides[get_db] = lambda: None
        self.addCleanup(app.dependency_overrides.clear)
        client = TestClient(app)
        text = 'Build Python APIs and retrieval augmented generation applications.'
        result = {'questions': [{'text': 'Explain retrieval.', 'type': 'technical'}]}
        with patch.object(settings, 'llm_api_key', 'test-only'), patch('app.routers.sessions.InterviewCoach.analyze_documents', new_callable=AsyncMock, return_value=result) as analyze:
            files = {'resume': ('resume.txt', text, 'text/plain')}
            response = client.post('/sessions/analyze', data={'jd_text': text}, files=files)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['assessment'], result)
            analyze.assert_awaited_once_with(text, text, 'technical')
            self.assertEqual(client.post('/sessions/analyze', files=files).status_code, 422)
            files['job_description'] = ('jd.txt', text, 'text/plain')
            self.assertEqual(client.post('/sessions/analyze', files=files).status_code, 200)

class SpeechTests(unittest.IsolatedAsyncioTestCase):
    async def test_stt_request_and_transcript(self):
        def respond(request):
            self.assertEqual(request.url.path, '/speech-to-text')
            self.assertEqual(request.headers['api-subscription-key'], 'test-only')
            self.assertIn(b'saaras:v3', request.content)
            self.assertIn(b'answer.webm', request.content)
            return httpx.Response(200, json={'transcript': 'I built an API.'})
        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        with patch.object(settings, 'sarvam_api_key', 'test-only'), patch('app.agents.stt.httpx.AsyncClient', return_value=client):
            self.assertEqual(await SarvamSTT().transcribe(b'audio', 'answer.webm', 'audio/webm'), 'I built an API.')

    async def test_tts_request_and_audio(self):
        def respond(request):
            payload = json.loads(request.content)
            self.assertEqual(payload['language_code'], 'en-IN')
            self.assertEqual(payload['output_audio_codec'], 'wav')
            return httpx.Response(200, json={'audios': [base64.b64encode(b'RIFFaudio').decode()]})
        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        with patch.object(settings, 'sarvam_api_key', 'test-only'), patch('app.agents.tts.httpx.AsyncClient', return_value=client):
            self.assertEqual(await SarvamTTS().synthesize('Describe your project.'), b'RIFFaudio')

    def test_defaults_and_provider_selection(self):
        self.assertEqual(SessionCreate(jd_text='role').stt_provider, 'sarvam')
        with patch.object(settings, 'stt_mode', 'local'), patch.object(settings, 'sarvam_api_key', ''):
            self.assertIsInstance(get_stt('sarvam'), LocalSTT)
            self.assertIsInstance(get_tts('sarvam'), LocalTTS)
            self.assertIsInstance(get_stt('whisper'), LocalSTT)
        with patch.object(settings, 'stt_mode', 'groq'):
            from app.agents.stt import GroqSTT
            self.assertIsInstance(get_stt('sarvam'), GroqSTT)
        with patch.object(settings, 'stt_mode', 'local'), patch.object(settings, 'sarvam_api_key', 'test-only'):
            self.assertIsInstance(get_stt('sarvam').primary, SarvamSTT)
            self.assertIsInstance(get_tts('sarvam').primary, SarvamTTS)

    async def test_sarvam_failure_falls_back_locally(self):
        primary_stt = AsyncMock()
        primary_stt.transcribe.side_effect = RuntimeError('quota exhausted')
        local_stt = AsyncMock()
        local_stt.transcribe.return_value = 'Local transcript'
        self.assertEqual(await FallbackSTT(primary_stt, local_stt).transcribe(b'audio', 'clip.webm', 'audio/webm'), 'Local transcript')
        local_stt.transcribe.assert_awaited_once_with(b'audio', 'clip.webm', 'audio/webm')
        primary_tts = AsyncMock()
        primary_tts.synthesize.side_effect = RuntimeError('network unavailable')
        local_tts = AsyncMock()
        local_tts.synthesize.return_value = b'RIFFaudio'
        self.assertEqual(await FallbackTTS(primary_tts, local_tts).synthesize('Hello'), b'RIFFaudio')
        local_tts.synthesize.assert_awaited_once_with('Hello')

    async def test_sarvam_success_does_not_use_local_model(self):
        primary = AsyncMock()
        primary.transcribe.return_value = 'Sarvam transcript'
        local = AsyncMock()
        self.assertEqual(await FallbackSTT(primary, local).transcribe(b'audio'), 'Sarvam transcript')
        local.transcribe.assert_not_awaited()
        primary.synthesize.return_value = b'RIFFsarvam'
        self.assertEqual(await FallbackTTS(primary, local).synthesize('Hello'), b'RIFFsarvam')
        local.synthesize.assert_not_awaited()
