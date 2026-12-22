"""Log lines this service is allowed to write.

The rule is simple and it is the reason this is a module rather than scattered `logger.info` calls: a log file
on a shop server gets copied, shipped and read by people who are not the trader. Tokens in a log let somebody
open the account. Customer names in a log turn an operational file into a customer record the shop never agreed
to keep. Audio in a log is a person's voice.

So the helpers take the fields they need and refuse the ones they do not. `log_turn` cannot be handed the
question at all unless consent was given, and `redact` exists because the exception strings coming out of httpx
include the request URL, which includes the query string, which can carry an id worth hiding.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Optional

LOGGER_NAME = "tradefair.ai"

# Bearer tokens, kobo amounts tied to a person, and anything that looks like a phone number or an email: none of
# them belong in a line written for an operator.
_TOKEN = re.compile(r"(?i)\b(bearer\s+)[a-z0-9._\-]{8,}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?234|0)[7-9]\d{8,9}(?!\d)")
_QUERY = re.compile(r"(\?)([^\s\"']+)")

MAX_FIELD = 160


def setup_logging(level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger(LOGGER_NAME)
    if not logger.handlers:
        handler = logging.StreamHandler()
        # A timestamp, level and message. Nothing else: a formatter that prints extra context is where a stray
        # dict of request data ends up on disk.
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False
    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


def redact(value: Any) -> str:
    """Scrub the things that must never be written, whatever produced them."""
    text = str(value or "")
    text = _TOKEN.sub(r"\1[redacted]", text)
    text = _EMAIL.sub("[email]", text)
    text = _PHONE.sub("[phone]", text)
    text = _QUERY.sub(r"\1[params]", text)
    return text[:MAX_FIELD]


def log_turn(
    *,
    user_id: str,
    business_id: str,
    role: str,
    tool: Optional[str],
    status: str,
    ms: float,
    language: str,
    source: str = "ai_service",
    error: Optional[str] = None,
    cached: bool = False,
    unmatched_question: Optional[str] = None,
    consent: bool = False,
) -> None:
    """One line per question. Fields, never prose, so the file can be counted later.

    `unmatched_question` is the only free text any log line ever carries, and it is dropped unless the trader
    opted in. Those lines are the whole feedback loop for phrases.json — without them, a Pidgin phrasing that
    never matches stays invisible forever.
    """
    fields = [
        f"event=turn",
        f"user={redact(user_id)[:40]}",
        f"business={redact(business_id)[:40]}",
        f"role={redact(role)[:40]}",
        f"tool={tool or '-'}",
        f"status={status}",
        f"ms={ms:.0f}",
        f"lang={language}",
        f"source={redact(source)}",
        f"cached={'1' if cached else '0'}",
    ]
    if error:
        fields.append(f"error={redact(error)}")
    if consent and unmatched_question:
        # Consent is checked here rather than at the call site, so a new endpoint cannot forget it by accident.
        fields.append(f"unmatched={redact(unmatched_question)}")
    get_logger().info(" ".join(fields))


def log_error(context: str, exc: Exception) -> None:
    get_logger().warning("event=error context=%s detail=%s", context, redact(f"{type(exc).__name__}: {exc}"))


def log_startup(settings) -> None:
    get_logger().info(
        "event=startup version=%s backend=%s model=%s voice=%s ollama=%s consent_logging=%s",
        settings.version,
        redact(settings.api_base_url),
        settings.ollama_model,
        settings.whisper_model,
        "on" if settings.ollama_enabled else "off",
        "on" if settings.log_unmatched_questions else "off",
    )


class Timer:
    """Elapsed milliseconds, used for the timing line the brief asks for."""

    def __init__(self) -> None:
        self._started = time.perf_counter()
        self.marks: dict[str, float] = {}

    def mark(self, name: str) -> float:
        elapsed = (time.perf_counter() - self._started) * 1000
        self.marks[name] = round(elapsed, 1)
        return elapsed

    @property
    def total_ms(self) -> float:
        return round((time.perf_counter() - self._started) * 1000, 1)
