"""Power BI Embedded token creation for authenticated student analytics."""
import logging

import httpx
from fastapi import HTTPException

from app.config import settings
from app.models import User

logger = logging.getLogger(__name__)
POWERBI_API = "https://api.powerbi.com/v1.0/myorg"
POWERBI_SCOPE = "https://analysis.windows.net/powerbi/api/.default"


def is_powerbi_configured() -> bool:
    return all((
        settings.powerbi_tenant_id,
        settings.powerbi_client_id,
        settings.powerbi_client_secret,
        settings.powerbi_workspace_id,
        settings.powerbi_report_id,
        settings.powerbi_rls_role,
    ))


def build_embed_token_payload(report_id: str, dataset_id: str, user_id: int, rls_role: str) -> dict:
    """Bind the Power BI token to the authenticated app user, never browser input."""
    return {
        "reports": [{"id": report_id, "allowEdit": False}],
        "datasets": [{"id": dataset_id}],
        "identities": [{
            "username": str(user_id),
            "roles": [rls_role],
            "datasets": [dataset_id],
        }],
    }


async def create_embed_config(user: User) -> dict:
    if not is_powerbi_configured():
        raise HTTPException(
            status_code=503,
            detail="Power BI analytics is not configured. Set the Power BI backend settings and restart the API.",
        )

    token_url = f"https://login.microsoftonline.com/{settings.powerbi_tenant_id}/oauth2/v2.0/token"
    report_url = (
        f"{POWERBI_API}/groups/{settings.powerbi_workspace_id}"
        f"/reports/{settings.powerbi_report_id}"
    )
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            auth_response = await client.post(token_url, data={
                "client_id": settings.powerbi_client_id,
                "client_secret": settings.powerbi_client_secret,
                "scope": POWERBI_SCOPE,
                "grant_type": "client_credentials",
            })
            auth_response.raise_for_status()
            powerbi_access_token = auth_response.json()["access_token"]
            headers = {"Authorization": f"Bearer {powerbi_access_token}"}

            report_response = await client.get(report_url, headers=headers)
            report_response.raise_for_status()
            report = report_response.json()
            dataset_id = report.get("datasetId")
            embed_url = report.get("embedUrl")
            if not dataset_id or not embed_url:
                raise ValueError("Power BI report metadata is incomplete")

            embed_response = await client.post(
                f"{POWERBI_API}/GenerateToken",
                headers=headers,
                json=build_embed_token_payload(
                    settings.powerbi_report_id,
                    dataset_id,
                    user.id,
                    settings.powerbi_rls_role,
                ),
            )
            embed_response.raise_for_status()
            embed = embed_response.json()
            if not embed.get("token"):
                raise ValueError("Power BI did not return an embed token")
    except httpx.HTTPStatusError as error:
        logger.warning("Power BI request failed with HTTP %s", error.response.status_code)
        raise HTTPException(
            status_code=502,
            detail="Power BI could not prepare the analytics report. Check the Power BI app, workspace, report, and RLS setup.",
        ) from error
    except (httpx.HTTPError, KeyError, ValueError) as error:
        logger.warning("Power BI embed setup failed (%s)", type(error).__name__)
        raise HTTPException(
            status_code=502,
            detail="Power BI could not prepare the analytics report. Check the backend configuration and Power BI connection.",
        ) from error

    return {
        "reportId": settings.powerbi_report_id,
        "embedUrl": embed_url,
        "accessToken": embed["token"],
        "expiration": embed.get("expiration"),
    }
