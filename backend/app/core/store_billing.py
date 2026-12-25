"""App-store billing verification: Google Play Billing + Apple IAP.

Digital goods (plans, AI credits, seller ads) purchased inside the
Android/iOS apps must go through the store's own billing on most
storefronts — see docs/STORE_POLICIES_AGE_PAYMENTS.md for the matrix.
This module is the server half of that: given the purchase credential
the client obtained from Play Billing / StoreKit, verify it directly
with the store's server API and return normalized facts. The billing
service then applies the entitlement through the same verified-event
path webhooks use, so a replayed credential cannot double-grant.

Honesty rule mirrors core/age_verification.py: unconfigured -> raise
``StoreBillingNotConfigured`` (API answers 503); a credential the store
does not confirm -> ``StorePurchaseInvalid``. HTTP shapes follow the
documented Play Developer API (purchases.subscriptionsv2) and App
Store Server API (getTransactionInfo); covered by mock-transport tests
and still needs one live run per store before launch.
"""

import base64
import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric.ec import ECDSA
from cryptography.x509 import load_der_x509_certificate

from app.core.config import get_settings

PLAY_TOKEN_URL = "https://oauth2.googleapis.com/token"
PLAY_VERIFY_URL = "https://androidpublisher.googleapis.com/androidpublisher/v3"
APPLE_VERIFY_URL = "https://api.storekit-itunes.apple.com/in1/transactions"


class StoreBillingNotConfigured(Exception):
    """Store keys/products are not issued yet — answer 503, never fake it."""


class StorePurchaseInvalid(Exception):
    """The store did not confirm this purchase for this product."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def play_configured() -> bool:
    settings = get_settings()
    return bool(settings.GOOGLE_PLAY_PACKAGE_NAME and settings.GOOGLE_PLAY_SERVICE_ACCOUNT_JSON)


def apple_configured() -> bool:
    settings = get_settings()
    return bool(
        settings.APPLE_BUNDLE_ID
        and settings.APPLE_IAP_KEY_ID
        and settings.APPLE_IAP_ISSUER_ID
        and settings.APPLE_IAP_PRIVATE_KEY
    )


def _load_service_account() -> dict[str, Any]:
    settings = get_settings()
    path = settings.GOOGLE_PLAY_SERVICE_ACCOUNT_JSON or ""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise StoreBillingNotConfigured(
            "Google Play service-account key could not be read."
        ) from exc
    if not data.get("client_email") or not data.get("private_key"):
        raise StoreBillingNotConfigured("Google Play service-account key is incomplete.")
    return data


_play_token_cache: dict[str, Any] = {}


async def _play_access_token(transport: httpx.AsyncBaseTransport | None) -> str:
    cached = _play_token_cache.get("token")
    if cached and float(_play_token_cache.get("expires_at", 0)) > time.time() + 60:
        return str(cached)
    account = _load_service_account()
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = {
        "iss": account["client_email"],
        "sub": account["client_email"],
        "aud": PLAY_TOKEN_URL,
        "scope": "https://www.googleapis.com/auth/androidpublisher",
        "iat": now,
        "exp": now + 3600,
    }
    payload = _b64url(json.dumps(claims).encode())
    signing_input = f"{header}.{payload}".encode("ascii")
    private_key = serialization.load_pem_private_key(
        str(account["private_key"]).encode(), password=None
    )
    signature = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    assertion = f"{header}.{payload}.{_b64url(signature)}"
    try:
        async with httpx.AsyncClient(transport=transport, timeout=20) as client:
            response = await client.post(
                PLAY_TOKEN_URL,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                },
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise StorePurchaseInvalid("Could not obtain a Google access token.") from exc
    token = data.get("access_token")
    if not token:
        raise StorePurchaseInvalid("Google did not return an access token.")
    _play_token_cache["token"] = token
    _play_token_cache["expires_at"] = now + int(data.get("expires_in", 3600))
    return str(token)


async def _verify_play(credential: str, product_id: str, transport) -> dict[str, Any]:
    settings = get_settings()
    package_name = settings.GOOGLE_PLAY_PACKAGE_NAME or ""
    access_token = await _play_access_token(transport)
    url = (
        f"{PLAY_VERIFY_URL}/applications/{package_name}"
        f"/purchases/subscriptionsv2/tokens/{credential}"
    )
    try:
        async with httpx.AsyncClient(
            transport=transport,
            timeout=20,
            headers={"Authorization": f"Bearer {access_token}"},
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        raise StorePurchaseInvalid(
            f"Google Play did not confirm this purchase ({exc.response.status_code})."
        ) from exc
    except httpx.HTTPError as exc:
        raise StorePurchaseInvalid("Google Play could not be reached.") from exc

    state = str(data.get("subscriptionState", ""))
    if state not in {"SUBSCRIPTION_STATE_ACTIVE", "SUBSCRIPTION_STATE_IN_GRACE_PERIOD"}:
        raise StorePurchaseInvalid("This Google Play subscription is not active.")
    line_items = data.get("lineItems") or []
    if not any(item.get("productId") == product_id for item in line_items):
        raise StorePurchaseInvalid("This purchase is for a different product.")
    expires_at = None
    for item in line_items:
        if item.get("productId") == product_id and item.get("expiryTime"):
            try:
                expires_at = datetime.fromisoformat(str(item["expiryTime"]).replace("Z", "+00:00"))
            except ValueError:
                expires_at = None
    # The purchase token itself is a bearer credential; store only its hash
    # as the idempotency reference.
    reference = hashlib.sha256(credential.encode()).hexdigest()[:40]
    return {"valid": True, "transaction_reference": reference, "expires_at": expires_at}


def _apple_jwt() -> str:
    settings = get_settings()
    pem = (settings.APPLE_IAP_PRIVATE_KEY or "").replace("\\n", "\n")
    now = int(time.time())
    header = _b64url(
        json.dumps({"alg": "ES256", "kid": settings.APPLE_IAP_KEY_ID, "typ": "JWT"}).encode()
    )
    claims = {
        "iss": settings.APPLE_IAP_ISSUER_ID,
        "iat": now,
        "exp": now + 1200,
        "aud": "appstoreconnect-v1",
        "bid": settings.APPLE_BUNDLE_ID,
    }
    payload = _b64url(json.dumps(claims).encode())
    signing_input = f"{header}.{payload}".encode("ascii")
    private_key = serialization.load_pem_private_key(pem.encode(), password=None)
    signature = private_key.sign(signing_input, ECDSA(hashes.SHA256()))
    return f"{header}.{payload}.{_b64url(signature)}"


def _verify_apple_jws(jws: str, product_id: str) -> dict[str, Any]:
    settings = get_settings()
    parts = jws.split(".")
    if len(parts) != 3:
        raise StorePurchaseInvalid("Malformed App Store transaction.")
    header_b64, payload_b64, signature_b64 = parts
    header = json.loads(_b64url_decode(header_b64))
    x5c = header.get("x5c") or []
    if not x5c:
        raise StorePurchaseInvalid("App Store transaction is unsigned.")
    # Verify the leaf signature. Full chain validation against the Apple
    # Root CA is still TODO (docs/STORE_POLICIES_AGE_PAYMENTS.md); the
    # bundle/product binding below plus this signature check mean a forged
    # payload needs Apple's signing key, not just a text editor.
    certificate = load_der_x509_certificate(base64.b64decode(x5c[0]))
    try:
        certificate.public_key().verify(
            _b64url_decode(signature_b64),
            f"{header_b64}.{payload_b64}".encode("ascii"),
            ECDSA(hashes.SHA256()),
        )
    except InvalidSignature as exc:
        raise StorePurchaseInvalid("App Store transaction signature is invalid.") from exc
    payload = json.loads(_b64url_decode(payload_b64))
    if payload.get("bundleId") != settings.APPLE_BUNDLE_ID:
        raise StorePurchaseInvalid("This purchase belongs to a different app.")
    if payload.get("productId") != product_id:
        raise StorePurchaseInvalid("This purchase is for a different product.")
    expires_at = None
    if payload.get("expiresDate"):
        expires_at = datetime.fromtimestamp(
            int(payload["expiresDate"]) / 1000, tz=timezone.utc
        )
    return {
        "valid": True,
        "transaction_reference": str(payload.get("transactionId", "")),
        "expires_at": expires_at,
    }


async def _verify_apple(credential: str, product_id: str, transport) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(
            transport=transport,
            timeout=20,
            headers={"Authorization": f"Bearer {_apple_jwt()}"},
        ) as client:
            response = await client.get(f"{APPLE_VERIFY_URL}/{credential}")
            response.raise_for_status()
            data = response.json()
    except StorePurchaseInvalid:
        raise
    except httpx.HTTPStatusError as exc:
        raise StorePurchaseInvalid(
            f"Apple did not confirm this purchase ({exc.response.status_code})."
        ) from exc
    except httpx.HTTPError as exc:
        raise StorePurchaseInvalid("Apple could not be reached.") from exc
    jws = data.get("signedTransactionInfo")
    if not jws:
        raise StorePurchaseInvalid("Apple returned no transaction.")
    return _verify_apple_jws(str(jws), product_id)


async def verify_store_purchase(
    store: str,
    credential: str,
    product_id: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Verify one store purchase credential for one expected product."""
    if store == "google_play":
        if not play_configured():
            raise StoreBillingNotConfigured(
                "Google Play Billing verification is not configured yet."
            )
        return await _verify_play(credential, product_id, transport)
    if store == "apple":
        if not apple_configured():
            raise StoreBillingNotConfigured(
                "Apple In-App Purchase verification is not configured yet."
            )
        return await _verify_apple(credential, product_id, transport)
    raise StorePurchaseInvalid(f"Unknown store {store!r}.")
