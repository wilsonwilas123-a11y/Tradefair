"""Age-verification provider adapter (Yoti).

Two jobs, both served by one provider session flow:

- ``self`` — a user proves they are over a threshold age (18) without us
  storing any document: facial age estimation with liveness, or a photo
  ID document whose date of birth is read and then discarded by the
  provider. Only the threshold result comes back to us.
- ``parental`` — a parent/guardian proves they are an adult and consents
  to a teen's use of restricted services. The verifying adult's ID is
  checked by the provider; we keep the consent record, never the images.

Honesty rule: while the provider is unconfigured every entry point raises
``AgeVerificationNotConfigured`` and the API answers 503. Nothing here
fakes a pass. The HTTP shapes follow Yoti's documented session API
(create session -> hosted flow -> fetch outcome); they are covered by
mock-transport tests and still need one live run against issued keys
before launch (docs/LAUNCH_AND_KEYS.md).
"""

from datetime import date
from typing import Any

import httpx

from app.core.config import get_settings

YOTI_BASE_URL = "https://api.yoti.com/api/v1"


class AgeVerificationNotConfigured(Exception):
    """No provider keys are issued yet — say so, never simulate success."""


class AgeVerificationError(Exception):
    """The provider answered, but not with something we can act on."""


def provider_name() -> str | None:
    settings = get_settings()
    if settings.AGE_ASSURANCE_PROVIDER.strip().lower() != "yoti":
        return None
    if not settings.YOTI_CLIENT_SDK_ID or not settings.YOTI_CLIENT_SECRET:
        return None
    return "Yoti"


def configured() -> bool:
    return provider_name() is not None


def _headers() -> dict[str, str]:
    settings = get_settings()
    return {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Yoti-Auth-Key": settings.YOTI_CLIENT_SECRET or "",
    }


def _apps_path() -> str:
    settings = get_settings()
    return f"{YOTI_BASE_URL}/apps/{settings.YOTI_CLIENT_SDK_ID}"


def _desired_scenarios(purpose: str, threshold_age: int) -> dict[str, Any]:
    settings = get_settings()
    checks: list[dict[str, Any]] = [
        {"type": "ID_DOCUMENT_AUTHENTICITY"},
        {"type": "ID_DOCUMENT_FACE_MATCH"},
        {"type": "LIVENESS"},
        {"type": "AGE_OVER", "config": {"age_threshold": threshold_age}},
    ]
    documents = [
        {"type": doc}
        for doc in ("PASSPORT", "DRIVING_LICENCE", "NATIONAL_ID", "RESIDENCE_PERMIT")
    ]
    scenario: dict[str, Any] = {
        "requested_checks": checks,
        "requested_documents": documents,
    }
    # Optional: with a public base URL the provider can call back, but the
    # outcome is always re-fetched server-side by session id, so the flow
    # works without it.
    if settings.PUBLIC_BASE_URL and not settings.PUBLIC_BASE_URL.startswith("http://localhost"):
        scenario["notification_url"] = (
            f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/v1/auth/age-assurance/callback"
        )
    return {"desired_scenarios": scenario}


async def create_session(
    *,
    purpose: str,
    threshold_age: int = 18,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Start a hosted verification session; returns its public handles."""
    if not configured():
        raise AgeVerificationNotConfigured(
            "Age verification is not configured yet (YOTI keys not issued)."
        )
    body = _desired_scenarios(purpose, threshold_age)
    try:
        async with httpx.AsyncClient(base_url=_apps_path(), headers=_headers(), transport=transport, timeout=20) as client:
            response = await client.post("/sessions", json=body)
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        raise AgeVerificationError(f"Provider rejected the session request ({exc.response.status_code}).") from exc
    except httpx.HTTPError as exc:
        raise AgeVerificationError("Provider could not be reached.") from exc

    session_id = payload.get("session_id") or payload.get("id")
    token = payload.get("client_session_token")
    if not session_id:
        raise AgeVerificationError("Provider response carried no session id.")
    result: dict[str, Any] = {
        "provider": "Yoti",
        "provider_session_id": str(session_id),
    }
    if token:
        result["client_session_token"] = token
        result["flow_url"] = f"https://www.yoti.com/flow/{token}"
    return result


def _parse_outcome(payload: dict[str, Any]) -> dict[str, Any]:
    """Reduce a provider outcome payload to the facts we may act on."""
    over_threshold: bool | None = None
    date_of_birth: date | None = None
    checks = payload.get("outcome") or payload.get("checks") or {}
    # Yoti nests completed checks by category; flatten defensively.
    flat: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "type" in node:
                flat.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(checks)
    for check in flat:
        check_type = str(check.get("type", ""))
        result = str(check.get("result", "")).upper()
        if check_type == "AGE_OVER" and result == "SUCCESS":
            over_threshold = True
        elif check_type == "AGE_UNDER" and result == "SUCCESS":
            over_threshold = False
        for attr in check.get("attributes") or []:
            if isinstance(attr, dict) and attr.get("name") == "date_of_birth":
                raw = str(attr.get("value", ""))[:10]
                try:
                    date_of_birth = date.fromisoformat(raw)
                except ValueError:
                    date_of_birth = None
    method = "yoti_face" if over_threshold is True and date_of_birth is None else "yoti_id"
    return {
        "over_threshold": over_threshold,
        "date_of_birth": date_of_birth,
        "method": method,
        "check_types": [str(c.get("type", "")) for c in flat],
    }


async def fetch_outcome(
    provider_session_id: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Fetch and reduce the outcome of a finished provider session."""
    if not configured():
        raise AgeVerificationNotConfigured(
            "Age verification is not configured yet (YOTI keys not issued)."
        )
    try:
        async with httpx.AsyncClient(base_url=_apps_path(), headers=_headers(), transport=transport, timeout=20) as client:
            response = await client.get(f"/sessions/{provider_session_id}")
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        raise AgeVerificationError(f"Provider could not return the session ({exc.response.status_code}).") from exc
    except httpx.HTTPError as exc:
        raise AgeVerificationError("Provider could not be reached.") from exc
    return _parse_outcome(payload if isinstance(payload, dict) else {})
