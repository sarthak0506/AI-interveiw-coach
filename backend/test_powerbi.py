import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app import powerbi


class FakeResponse:
    def __init__(self, data):
        self.data = data
        self.status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return self.data


class FakeAsyncClient:
    def __init__(self, **kwargs):
        self.post = AsyncMock(side_effect=[
            FakeResponse({"access_token": "entra-token"}),
            FakeResponse({"token": "embed-token", "expiration": "later"}),
        ])
        self.get = AsyncMock(return_value=FakeResponse({
            "datasetId": "dataset-id",
            "embedUrl": "https://app.powerbi.com/reportEmbed?reportId=report-id",
        }))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None


class PowerBIEmbedTests(unittest.IsolatedAsyncioTestCase):
    def test_embed_token_identity_is_derived_from_authenticated_user(self):
        payload = powerbi.build_embed_token_payload("report", "dataset", 47, "StudentAccess")
        self.assertEqual(payload["identities"], [{
            "username": "47",
            "roles": ["StudentAccess"],
            "datasets": ["dataset"],
        }])
        self.assertFalse(payload["reports"][0]["allowEdit"])

    async def test_missing_configuration_returns_service_unavailable(self):
        with patch.object(powerbi.settings, "powerbi_tenant_id", ""):
            with self.assertRaises(HTTPException) as raised:
                await powerbi.create_embed_config(SimpleNamespace(id=47))
        self.assertEqual(raised.exception.status_code, 503)

    async def test_generates_embed_token_and_report_config(self):
        values = {
            "powerbi_tenant_id": "tenant",
            "powerbi_client_id": "client",
            "powerbi_client_secret": "secret",
            "powerbi_workspace_id": "workspace",
            "powerbi_report_id": "report",
            "powerbi_rls_role": "StudentAccess",
        }
        with patch.multiple(powerbi.settings, **values), \
             patch.object(powerbi.httpx, "AsyncClient", FakeAsyncClient):
            result = await powerbi.create_embed_config(SimpleNamespace(id=47))
        self.assertEqual(result, {
            "reportId": "report",
            "embedUrl": "https://app.powerbi.com/reportEmbed?reportId=report-id",
            "accessToken": "embed-token",
            "expiration": "later",
        })


if __name__ == "__main__":
    unittest.main()
