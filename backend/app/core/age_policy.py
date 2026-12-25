"""Per-country age policy: consent ages, teen bands, and service gates.

Research basis and the full per-country tables live in
``docs/STORE_POLICIES_AGE_PAYMENTS.md``. The model implemented here:

- Accounts require age >= 13 everywhere (enforced at the schema layer;
  under-13s trigger COPPA / Play Families duties we never accept).
- Below a country's digital-consent age (GDPR Art. 8 and equivalents —
  13 to 16 depending on the country), consent must come from a holder of
  parental responsibility, and that parent's identity is verified by an
  external provider (or manual review) before the consent counts. A
  self-ticked "my parent agrees" box is not consent anywhere strict.
- 18+ services (checkout, delivery booking, payout account, seller ads,
  store purchases) additionally require age >= 18 **or** a verified
  parental consent for users aged 13-17.
- Nigeria is deliberately outside this machinery (product decision):
  the policy reports ``enforced=False`` there, so gates never block NG
  accounts. Unknown or blank countries are likewise unenforced until the
  user sets one — the policy then applies from that moment.
- A missing date of birth is treated conservatively (under 18), matching
  the existing ``is_under_18`` behaviour.
"""

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# Countries where heightening age assurance is the regulatory expectation
# (UK Online Safety Act, EU GDPR/DSA enforcement, AU/US state regimes...).
# This set predates this module; it lives here now so the status endpoint
# and the gates read one table.
STRICT_AGE_ASSURANCE_COUNTRIES: frozenset[str] = frozenset(
    {
        "US", "GB", "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI",
        "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL",
        "PL", "PT", "RO", "SK", "SI", "ES", "SE", "CA", "AU", "KR", "JP",
        "BR", "CN", "NZ", "CH", "NO", "IS", "LI",
    }
)

# Age below which parental consent is required for information-society
# services, per country (GDPR Art. 8(1) as transposed; UK DPA 2018 s.9 = 13;
# US COPPA = 13; CA = 13 federal practice). Countries in the strict set but
# absent here fall back to DEFAULT_CONSENT_AGE.
CONSENT_AGES: dict[str, int] = {
    # 13
    "BE": 13, "DK": 13, "EE": 13, "FI": 13, "GB": 13, "LV": 13, "MT": 13,
    "PT": 13, "SE": 13, "US": 13, "CA": 13,
    # 14
    "AT": 14, "BG": 14, "CY": 14, "ES": 14, "IT": 14, "LT": 14,
    # 15
    "CZ": 15, "FR": 15, "GR": 15,
    # 16
    "DE": 16, "HU": 16, "IE": 16, "LU": 16, "NL": 16, "PL": 16, "RO": 16,
    "SK": 16,
}
DEFAULT_CONSENT_AGE = 16

# Product decision: the strict teen machinery applies outside Nigeria.
EXCLUDED_COUNTRIES: frozenset[str] = frozenset({"NG"})

MIN_ACCOUNT_AGE = 13  # also enforced in the auth schemas

# Services an under-18 may use only with verified parental consent.
ADULT_SERVICES: frozenset[str] = frozenset(
    {"checkout", "store_purchase", "delivery_booking", "payout_account", "seller_ads"}
)
# Account-level services a below-consent-age user may use only with consent.
CONSENT_SERVICES: frozenset[str] = frozenset({"publish_listing"})

# Photo-ID documents a teenager can realistically present, per market.
# The primary route everywhere is facial age estimation (no document at
# all); these exist for users who fail or refuse the selfie check. Every
# market also gets the parent-verifies-with-ID route.
_YOUNG_PERSON_DOCUMENTS: dict[str, list[str]] = {
    "GB": ["CitizenCard (13-15 / 16-17 PASS card)", "Young Scot NEC",
           "passport", "driving licence"],
    "US": ["state ID card", "passport"],
    "CA": ["provincial photo ID card", "provincial health card", "passport"],
    "AU": ["passport", "learner licence", "state Photo Card"],
    "DE": ["Personalausweis (national ID card)", "passport"],
    "FR": ["carte nationale d'identité", "passport"],
    "ES": ["DNI (national ID card)", "passport"],
    "IT": ["carta d'identità", "passport"],
    "NL": ["identiteitskaart", "passport"],
    "BE": ["eID card", "passport"],
    "IE": ["passport", "driving licence", "Garda age card"],
}
_DEFAULT_DOCUMENTS = ["passport", "national ID card", "residence permit"]


@dataclass(frozen=True)
class CountryAgePolicy:
    country: str
    consent_age: int
    assurance_required: bool
    enforced: bool


def policy_for(country_code: str | None) -> CountryAgePolicy:
    code = (country_code or "").strip().upper()
    known = code in CONSENT_AGES or code in STRICT_AGE_ASSURANCE_COUNTRIES
    return CountryAgePolicy(
        country=code,
        consent_age=CONSENT_AGES.get(code, DEFAULT_CONSENT_AGE),
        assurance_required=code in STRICT_AGE_ASSURANCE_COUNTRIES,
        enforced=known and code not in EXCLUDED_COUNTRIES and len(code) == 2,
    )


def age_on(birth_date: date, today: date | None = None) -> int:
    today = today or datetime.now(timezone.utc).date()
    return today.year - birth_date.year - (
        (today.month, today.day) < (birth_date.month, birth_date.day)
    )


def age_band(age: int | None) -> str:
    if age is None:
        return "unknown"
    if age < 13:
        return "under_13"
    if age <= 15:
        return "13_15"
    if age < 18:
        return "16_17"
    return "adult"


@dataclass(frozen=True)
class AgeAssessment:
    enforced: bool
    assurance_required: bool
    consent_age: int
    age: int | None
    band: str
    below_consent_age: bool
    needs_parental_consent: bool
    parental_consent_verified: bool
    adult_service_allowed: bool
    consent_service_allowed: bool

    def as_public_dict(self) -> dict[str, Any]:
        return {
            "enforced": self.enforced,
            "assurance_required": self.assurance_required,
            "consent_age": self.consent_age,
            "age": self.age,
            "age_band": self.band,
            "below_consent_age": self.below_consent_age,
            "needs_parental_consent": self.needs_parental_consent,
            "parental_consent_verified": self.parental_consent_verified,
            "adult_service_allowed": self.adult_service_allowed,
            "consent_service_allowed": self.consent_service_allowed,
        }


def assess(
    date_of_birth: date | None,
    country_code: str | None,
    *,
    parental_consent_verified: bool = False,
) -> AgeAssessment:
    policy = policy_for(country_code)
    age = age_on(date_of_birth) if date_of_birth is not None else None
    if not policy.enforced:
        # Outside the strict regime (NG / unset country): no new blocks.
        # The pre-existing conservative is_under_18 still applies elsewhere.
        return AgeAssessment(
            enforced=False,
            assurance_required=policy.assurance_required,
            consent_age=policy.consent_age,
            age=age,
            band=age_band(age),
            below_consent_age=False,
            needs_parental_consent=False,
            parental_consent_verified=parental_consent_verified,
            adult_service_allowed=True,
            consent_service_allowed=True,
        )
    below_consent = age is None or age < policy.consent_age
    needs_consent = below_consent and not parental_consent_verified
    adult_allowed = parental_consent_verified or (age is not None and age >= 18)
    return AgeAssessment(
        enforced=True,
        assurance_required=policy.assurance_required,
        consent_age=policy.consent_age,
        age=age,
        band=age_band(age),
        below_consent_age=below_consent,
        needs_parental_consent=needs_consent,
        parental_consent_verified=parental_consent_verified,
        adult_service_allowed=adult_allowed,
        consent_service_allowed=parental_consent_verified or not below_consent,
    )


def assurance_methods(country_code: str | None) -> list[dict[str, Any]]:
    """Neutral verification routes offered in this country.

    Order matters for copy, not for law: the selfie (facial age
    estimation) route needs no document at all; photo ID serves users who
    cannot or will not use it; the parent route covers consent itself.
    """
    code = (country_code or "").upper()
    documents = _YOUNG_PERSON_DOCUMENTS.get(code, _DEFAULT_DOCUMENTS)
    return [
        {"key": "facial_age_estimation", "label": "Selfie age check (no ID document needed)"},
        {"key": "photo_id", "label": "Photo ID document", "documents": documents},
        {"key": "parent_id", "label": "Parent or guardian verifies with their ID"},
    ]


async def latest_parental_consent(db: AsyncSession, user_id: str):
    """The user's most recent parental-consent record, any status."""
    from app.modules.auth.models import ParentalConsent

    return await db.scalar(
        select(ParentalConsent)
        .where(ParentalConsent.teen_user_id == user_id)
        .order_by(ParentalConsent.created_at.desc())
        .limit(1)
    )


async def parental_consent_verified(db: AsyncSession, user_id: str) -> bool:
    from app.modules.auth.models import ParentalConsent

    row = await db.scalar(
        select(ParentalConsent.id)
        .where(
            ParentalConsent.teen_user_id == user_id,
            ParentalConsent.status == "verified",
        )
        .limit(1)
    )
    return row is not None


_ADULT_BLOCKED = (
    "This service is for adults. If you are under 18, a parent or guardian "
    "must first verify their ID and give consent."
)
_CONSENT_BLOCKED = (
    "A parent or guardian must first verify their ID and give consent "
    "before this can be used."
)


async def require_service_access(
    db: AsyncSession, user: Any, service: str
) -> AgeAssessment:
    """Gate one named service for this user; 403 with plain guidance if not.

    Callers name a service from ADULT_SERVICES / CONSENT_SERVICES. Any
    other name passes through — this helper enforces the named sets, it
    does not guess at new ones.
    """
    verified = False
    if service in ADULT_SERVICES or service in CONSENT_SERVICES:
        verified = await parental_consent_verified(db, str(user.id))
    result = assess(
        user.date_of_birth,
        user.country_code,
        parental_consent_verified=verified,
    )
    if service in ADULT_SERVICES and not result.adult_service_allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_ADULT_BLOCKED)
    if service in CONSENT_SERVICES and not result.consent_service_allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_CONSENT_BLOCKED)
    return result
