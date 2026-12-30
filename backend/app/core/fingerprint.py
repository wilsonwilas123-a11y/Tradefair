"""Automation fingerprinting: score the signals the client reports.

The client script (frontend/src/security/automationSignals.ts) reports what a
browser exposes. None of this is proof on its own. Real users can have odd
setups. The verdict is flagged when several signals agree, or when one
strong signal (a webdriver flag, a headless user agent) is present.

The reasons stay server-side. The client only ever receives a generic refusal.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

SOFTWARE_RENDERERS = ("swiftshader", "llvmpipe", "mesa offscreen")
STRONG_REASONS = {"navigator.webdriver", "headless user agent"}


@dataclass
class Verdict:
    score: int
    reasons: list[str] = field(default_factory=list)

    @property
    def strong(self) -> bool:
        """A single hard automation marker (webdriver flag, headless UA)."""
        return bool(STRONG_REASONS & set(self.reasons))

    @property
    def flagged(self) -> bool:
        return self.strong or len(self.reasons) >= 2 or self.score >= 40


def score(signals: dict[str, Any]) -> Verdict:
    reasons: list[tuple[str, int]] = []
    ua = str(signals.get("ua") or "")
    # Android WebViews carry "; wv)" and have no window.chrome; they are real apps,
    # not automation. Without this, every Android sign-in would look like two weak hints.
    in_webview = "; wv)" in ua
    claims_chrome = "Chrome/" in ua and "Edg/" not in ua and not in_webview
    if signals.get("webdriver") is True:
        reasons.append(("navigator.webdriver", 40))
    if "HeadlessChrome" in ua:
        reasons.append(("headless user agent", 40))
    renderer = str(signals.get("webgl_renderer") or "").lower()
    if any(s in renderer for s in SOFTWARE_RENDERERS):
        reasons.append(("software renderer", 30))
    if claims_chrome and signals.get("chrome_runtime") is False:
        reasons.append(("chrome runtime missing", 20))
    if claims_chrome and signals.get("plugins") == 0:
        reasons.append(("no plugins in chrome", 10))
    if signals.get("languages") == []:
        reasons.append(("no languages", 15))
    perm, notif = signals.get("permissions_notification"), signals.get("notification_permission")
    if perm == "prompt" and notif == "denied":
        reasons.append(("permissions mismatch", 20))
    probe = signals.get("stack_probe_ms")
    if isinstance(probe, (int, float)) and probe > 50:
        reasons.append(("debugger or CDP latency", 15))
    if signals.get("hardware_concurrency") in (0, None):
        reasons.append(("no hardware concurrency", 10))
    return Verdict(score=sum(p for _, p in reasons), reasons=[r for r, _ in reasons])


_FINGERPRINT_KEYS = ("ua", "platform", "languages", "webgl_vendor", "webgl_renderer",
                     "screen", "timezone", "hardware_concurrency")


def fingerprint_id(signals: dict[str, Any]) -> str:
    """Stable hash over the fields that describe the device, not the moment."""
    canonical = json.dumps({k: signals.get(k) for k in _FINGERPRINT_KEYS}, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:32]
