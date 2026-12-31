"""Regression tests for the hardening ported from main into the merged branch.

- Path normalisation: exemptions from request signing and from the health/well-known bypass are decided on the
  normalised path, so traversal and doubled slashes cannot slip a protected route past the check.
- Webhook exemption: anchored to the real provider callback routes, not any path that contains "/webhook".
"""

import pytest

from app.core.request_signing import _is_webhook_path
from app.core.security_middleware import is_public_infra_path, normalize_path


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("/api/v1/payments/../../admin", "/api/admin"),
        ("//api//v1///payments", "/api/v1/payments"),
        ("/api/v1\\payments", "/api/v1/payments"),
        ("", "/"),
    ],
)
def test_normalize_path_collapses_traversal_and_separators(raw, expected):
    assert normalize_path(raw) == expected


def test_traversal_out_of_health_is_not_public():
    # Before normalisation this looked like /health/... and skipped the signing check.
    assert is_public_infra_path("/health/../api/v1/payments/confirm") is False


def test_health_and_well_known_stay_public():
    assert is_public_infra_path("/health") is True
    assert is_public_infra_path("/health/details") is True
    assert is_public_infra_path("/.well-known/jwks.json") is True


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/webhooks/paystack",
        "/api/v1/webhooks/opay",
        "/api/v1/webhooks/stripe",
        "/api/v1/webhook",
        "/api/v1/billing/webhook",
        "/api/v1/billing/webhooks/paystack",
        "/api/v1/partners/acme-shop/webhook",
    ],
)
def test_real_provider_callbacks_are_exempt(path):
    assert _is_webhook_path(path, "/api/v1") is True


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/webhook-logs",
        "/api/v1/webhooksettings",
        "/api/v1/payments/webhookish",
        "/api/v1/orders/webhook/../../admin/users",
        "/webhook",
        "/api/webhook",
    ],
)
def test_look_alike_paths_are_not_exempt(path):
    normalized = normalize_path(path)
    assert _is_webhook_path(normalized, "/api/v1") is False
