"""Currency and timezone a country's businesses use, derived from the account's country.

The signup country (``User.country_code``) is the source of truth. A business created during setup
does not ask for its currency or timezone; it takes them from this table. A caller may still send
explicit values, which win.

Countries outside the table fall back to Nigeria's values, the platform default, rather than
guessing a currency for a market we have not configured.
"""

from app.core.config import get_settings

COUNTRY_DEFAULTS: dict[str, tuple[str, str]] = {
    "NG": ("NGN", "Africa/Lagos"),
    "GH": ("GHS", "Africa/Accra"),
    "KE": ("KES", "Africa/Nairobi"),
}


def normalise_country(code: str | None) -> str:
    """The upper-cased ISO alpha-2 code, or Nigeria when nothing is known."""
    value = (code or "").strip().upper()
    return value if len(value) == 2 else "NG"


def defaults_for_country(code: str | None) -> tuple[str, str]:
    """(currency, timezone) for a country code."""
    country = normalise_country(code)
    if country in COUNTRY_DEFAULTS:
        return COUNTRY_DEFAULTS[country]
    return get_settings().DEFAULT_CURRENCY.upper(), "Africa/Lagos"
