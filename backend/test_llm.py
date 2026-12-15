import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.agents.llm import _post_gemini_with_retry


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


if __name__ == "__main__":
    unittest.main()
