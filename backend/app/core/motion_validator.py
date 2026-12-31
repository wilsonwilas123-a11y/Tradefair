"""Motion Telemetry Validator dependency for sensitive endpoints.

Validates the ``X-TF-Motion`` header containing a JSON array of recent live
accelerometer/gyroscope float readings captured on-device:
1. Parses JSON array and validates numeric finiteness and sample count.
2. Computes sample variance / standard deviation; rejects (403) if zero or below
   realistic human micro-tremor thresholds (catches emulators & static mocks).
3. Hashes the raw payload and stores ``motion_hash:{device_id}:{hash}`` in Redis.
   If the exact payload was submitted previously by the device, revokes
   ``device_key:{device_id}`` immediately and returns ``403 Forbidden``.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from fastapi import Header, HTTPException, Request, status

from app.core.config import get_settings
from app.core.integrity import get_security_store

_LEGACY_HEADER_SERVER_TIME = "X-TF-Server-Time"


def _forbidden(detail: str = "Motion telemetry verification failed.") -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _extract_float_series(parsed: Any) -> list[float]:
    if not isinstance(parsed, list) or not parsed:
        raise _forbidden()

    samples: list[float] = []
    for item in parsed:
        if isinstance(item, bool):
            raise _forbidden()
        if isinstance(item, (int, float)):
            val = float(item)
            if not math.isfinite(val):
                raise _forbidden()
            samples.append(val)
        elif isinstance(item, list):
            # Support nested per-frame vectors such as [ax, ay, az, gx, gy, gz]
            numeric = [float(v) for v in item if isinstance(v, (int, float)) and not isinstance(v, bool)]
            if not numeric or len(numeric) != len(item):
                raise _forbidden()
            if not all(math.isfinite(v) for v in numeric):
                raise _forbidden()
            samples.append(math.sqrt(sum(v * v for v in numeric)))
        else:
            raise _forbidden()
    return samples


def compute_motion_variance(samples: list[float]) -> tuple[float, float]:
    """Return ``(variance, std_dev)`` over float readings."""
    n = len(samples)
    if n < 2:
        return 0.0, 0.0
    mean = sum(samples) / n
    variance = sum((x - mean) ** 2 for x in samples) / n
    return variance, math.sqrt(variance)


async def require_motion_telemetry(
    request: Request,
    x_tf_motion: str | None = Header(default=None, alias="X-TF-Motion"),
    x_tf_device: str | None = Header(default=None, alias="X-TF-Device"),
) -> None:
    """FastAPI dependency enforcing live non-replayed motion telemetry on sensitive routes."""
    settings = get_settings()
    raw_motion = (x_tf_motion or "").strip()
    device_id = (x_tf_device or "").strip()
    has_device_hmac = bool(request.headers.get(_LEGACY_HEADER_SERVER_TIME))

    # Preserve legacy v1./v2. request-signing tests when the new Device HMAC &
    # motion validation modes are not active.
    if raw_motion and (raw_motion.startswith("v1.") or raw_motion.startswith("v2.")):
        if not has_device_hmac and not settings.DEVICE_HMAC_REQUIRED and not settings.MOTION_VALIDATION_REQUIRED:
            return
        raise _forbidden()

    enforce = (
        bool(raw_motion)
        or settings.MOTION_VALIDATION_REQUIRED
        or settings.DEVICE_HMAC_REQUIRED
        or settings.ATTESTATION_REQUIRED
        or has_device_hmac
    )
    if not enforce:
        return

    if not raw_motion or not device_id or len(raw_motion) > 8192:
        raise _forbidden()

    try:
        parsed = json.loads(raw_motion)
    except (ValueError, TypeError) as exc:
        raise _forbidden() from exc

    samples = _extract_float_series(parsed)
    if len(samples) < max(2, settings.MOTION_MIN_SAMPLES):
        raise _forbidden()

    variance, std_dev = compute_motion_variance(samples)
    if variance <= 0.0 or variance < settings.MOTION_MIN_VARIANCE or std_dev <= 0.0:
        raise _forbidden()

    payload_hash = hashlib.sha256(raw_motion.encode("utf-8")).hexdigest()
    store = get_security_store()
    motion_key = f"motion_hash:{device_id}:{payload_hash}"
    claimed = await store.set(
        motion_key,
        "1",
        ex=max(60, settings.MOTION_HASH_TTL_SECONDS),
        nx=True,
    )
    if not claimed:
        # Replay of an identical motion trace immediately revokes the device signing key.
        await store.delete(f"device_key:{device_id}")
        raise _forbidden()
