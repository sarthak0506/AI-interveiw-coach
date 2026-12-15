import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from app.agents.llm import FallbackLLM, LLMFallbackFailed, _post_gemini_with_retry
from app.routers.sessions import _document_analysis_error


def status_error(status):
    request = httpx.Request("POST", "https://provider.test")
    return httpx.HTTPStatusError("rejected", request=request, response=httpx.Response(status, request=request))


def failing(error):
    provider = MagicMock()
    provider.generate = AsyncMock(side_effect=error)
    return provider


class GeminiRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_retries_a_transient_provider_503_once(self):
        statuses = iter((503, 200))
        calls = 0

        def respond(request):
            nonlocal calls
            calls += 1
            status = next(statuses)
            if status == 200:
                return httpx.Response(status, json={"ok": True})
            return httpx.Response(status, json={"error": {"status": "UNAVAILABLE"}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch("app.agents.llm.asyncio.sleep", new_callable=AsyncMock):
                response = await _post_gemini_with_retry(client, "https://gemini.test", {}, {})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, 2)

    async def test_does_not_retry_non_transient_provider_errors(self):
        calls = 0

        def respond(request):
            nonlocal calls
            calls += 1
            return httpx.Response(400, json={"error": {"status": "INVALID_ARGUMENT"}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch("app.agents.llm.asyncio.sleep", new_callable=AsyncMock) as sleep:
                with self.assertRaises(httpx.HTTPStatusError):
                    await _post_gemini_with_retry(client, "https://gemini.test", {}, {})

        self.assertEqual(calls, 1)
        sleep.assert_not_awaited()


class FallbackErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_fallback_failure_keeps_both_errors(self):
        llm = FallbackLLM(failing(httpx.ReadTimeout("slow")), failing(status_error(401)))

        with self.assertLogs("app.agents.llm", "WARNING"):
            with self.assertRaises(LLMFallbackFailed) as caught:
                await llm.generate("system", [])

        self.assertIsInstance(caught.exception.primary_error, httpx.ReadTimeout)
        self.assertEqual(caught.exception.fallback_error.response.status_code, 401)


class DocumentAnalysisMessageTests(unittest.TestCase):
    def test_names_the_fallback_key_when_only_groq_rejects_it(self):
        error = LLMFallbackFailed(httpx.ReadTimeout("slow"), status_error(401))
        self.assertEqual(_document_analysis_error(error), (
            502,
            "Gemini did not respond in time, and the Groq fallback rejected FALLBACK_API_KEY. "
            "Check FALLBACK_API_KEY in backend/.env, or leave it empty to turn the fallback off.",
        ))

    def test_names_both_keys_when_both_are_rejected(self):
        detail = _document_analysis_error(LLMFallbackFailed(status_error(401), status_error(401)))[1]
        self.assertTrue(detail.startswith(
            "Gemini rejected LLM_API_KEY, and the Groq fallback rejected FALLBACK_API_KEY. Check LLM_API_KEY in backend/.env."
        ))

    def test_both_slow_is_a_timeout(self):
        status, detail = _document_analysis_error(LLMFallbackFailed(httpx.ReadTimeout("a"), httpx.ReadTimeout("b")))
        self.assertEqual(status, 504)
        self.assertIn("Please try again shortly.", detail)

    def test_gemini_only_rejection_still_names_llm_key(self):
        self.assertIn("LLM_API_KEY", _document_analysis_error(status_error(401))[1])


if __name__ == "__main__":
    unittest.main()
