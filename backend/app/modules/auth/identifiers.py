"""Helpers for resolving and normalizing login identifiers."""

import re

from app.modules.auth.schemas import normalize_phone


def resolve_identifier_type(identifier: str, explicit: str | None = None) -> str:
    """Decide whether a login identifier is a phone number, email, or business name."""
    if explicit in ("phone", "email", "business_name"):
        return explicit
    if "@" in identifier:
        return "email"
    compact = re.sub(r"[\s\-()]", "", identifier)
    if compact.startswith("+"):
        compact = compact[1:]
    if compact.isdigit():
        return "phone"
    return "business_name"


def login_rate_key(identifier: str, identifier_type: str, country_code: str) -> str:
    """Build the stable key used by the per-identifier login limiter."""
    if identifier_type == "email":
        return f"email:{identifier.strip().lower()}"
    if identifier_type == "phone":
        try:
            normalized = normalize_phone(identifier, country_code)
        except ValueError:
            normalized = identifier.strip()
        return f"phone:{normalized}"
    # Business-name matching is case-sensitive, but the lockout key is
    # lowercased so repeated attempts against the same name with different
    # casing still count toward one identifier's limit.
    return f"business:{identifier.strip().lower()}"
