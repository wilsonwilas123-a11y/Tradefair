from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.auth.schemas import _EMAIL_RE, SavedLocationIn

from app.modules.businesses.models import OperatingType, ShopPosition, VerificationStatus


def normalise_site(position: str | None, market_name: str | None,
                   street_name: str | None) -> tuple[str | None, str | None, str | None]:
    """Where the shop sits decides which name must be present. Returns the values to store.

    The enum already limits `position` to three values. What it cannot express is the dependency:
    "Inside Market" with no market name is a shop no buyer can find, and that is precisely the row
    the setup screen would otherwise save happily.

    A name belonging to the *other* position is cleared rather than rejected. A client that switches
    from market to street usually still holds the old text in form state, and a 422 there would punish
    a correct intent for a stale field - while storing both would leave the record self-contradictory.
    """
    market = (market_name or "").strip() or None
    street = (street_name or "").strip() or None
    if position == ShopPosition.INSIDE_MARKET.value:
        if not market:
            raise ValueError("Name the market the shop sits in, so buyers can find it.")
        return market, None, None
    if position in (ShopPosition.ON_STREET.value, ShopPosition.ALONG_ROAD.value):
        if not street:
            raise ValueError("Name the street or road. Without it a rider has nowhere to go.")
        return None, street, None
    if position is not None:
        raise ValueError(f"Unknown shop position: {position}")
    return market, street, None


class BusinessCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    category: str = Field(..., min_length=2, max_length=80)
    operating_type: OperatingType = OperatingType.RETAILER
    description: str | None = Field(default=None, max_length=1000)
    # Optional: when absent, the country comes from the owner's signup country and the currency and
    # timezone from that country (see app.core.country_defaults).
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    timezone: str | None = Field(default=None, min_length=3, max_length=40)
    state: str | None = Field(default=None, max_length=60)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    operating_hours: dict[str, Any] | None = None
    bank_names: list[str] | None = None
    has_employees: bool = False
    employees_have_phones: bool | None = None
    has_multiple_branches: bool = False
    uses_existing_software: bool | None = None
    existing_software_name: str | None = Field(default=None, max_length=120)
    shop_position: ShopPosition | None = None
    market_name: str | None = Field(default=None, max_length=160)
    street_name: str | None = Field(default=None, max_length=160)
    line_block: str | None = Field(default=None, max_length=80)
    # Shop pin from the Maps picker at setup (optional; settable later via
    # PUT /businesses/{id}/location). All three together or none.
    location_lat: float | None = Field(default=None, ge=-90, le=90)
    location_lng: float | None = Field(default=None, ge=-180, le=180)
    location_address: str | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def _location_complete(self):
        check_location_complete(self.location_lat, self.location_lng, self.location_address)
        return self

    @model_validator(mode="after")
    def _site_matches_position(self):
        market, street, _ = normalise_site(
            self.shop_position.value if self.shop_position else None, self.market_name, self.street_name
        )
        self.market_name, self.street_name = market, street
        self.line_block = (self.line_block or "").strip() or None
        return self


def check_location_complete(lat: float | None, lng: float | None, address: str | None) -> None:
    """A saved shop pin is all-or-nothing: coordinates without the formatted
    address (or the reverse) cannot be reused at booking time, so a partial
    pin is refused here rather than stored half-usable."""
    values = (lat, lng, (address or "").strip() or None)
    if any(v is not None for v in values) and any(v is None for v in values):
        raise ValueError(
            "A shop location pin needs latitude, longitude and formatted address together."
        )


# Columns the backend derives from real events: hiring someone sets
# has_employees/employees_have_phones (staff.py:305-308) and creating a branch sets
# has_multiple_branches (service.py:162-163). They were also writable here, so a client
# could erase what the server had observed — hire a cashier, add a branch, then PATCH all
# three false and the business keeps the staff and the branch while reporting neither.
# Nothing recomputes them on read, so the wrong value stayed. They remain accepted on
# create, where they are the owner's declared onboarding intent.
DERIVED_SIGNAL_FIELDS = ("has_employees", "employees_have_phones", "has_multiple_branches")


# The columns that describe who the shop is to a buyer, as opposed to how the business is
# run. They moved out of this model into StorefrontUpdate, which only the owner may write.
STOREFRONT_FIELDS = (
    "name",
    "description",
    "phone",
    "email",
    "logo_url",
    "cover_image_url",
    "tagline",
    "announcement",
    "social_links",
    "is_discoverable",
    "contact_whatsapp",
)


class BusinessUpdate(BaseModel):
    """The operating record: how the business runs, not how it presents itself.

    `name`, `description`, `phone` and `email` are deliberately absent. They used to be here,
    which meant any member holding `business:manage` could rename the shop, change its public
    phone number, or rewrite the description buyers read — a cashier who can close a till
    should not be able to re-point the shop's contact details at their own number. Those four
    now move only through `PATCH /businesses/{id}/storefront`, which refuses non-owners. A
    client that still sends them gets a 422 naming the route to use, not a silent ignore.
    """

    category: str | None = Field(default=None, min_length=2, max_length=80)
    operating_type: OperatingType | None = None
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    timezone: str | None = Field(default=None, min_length=3, max_length=40)
    state: str | None = Field(default=None, max_length=60)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=255)
    operating_hours: dict[str, Any] | None = None
    bank_names: list[str] | None = None
    has_employees: bool | None = None
    employees_have_phones: bool | None = None
    has_multiple_branches: bool | None = None
    uses_existing_software: bool | None = None
    existing_software_name: str | None = Field(default=None, max_length=120)
    # The site is part of the operating record, not the shop's public identity, so it is editable
    # here and not on /storefront: a manager who renews a tenancy may correct "Line 4" without
    # being the owner. BusinessCreate applies the same position/name rule on update below.
    shop_position: ShopPosition | None = None
    market_name: str | None = Field(default=None, max_length=160)
    street_name: str | None = Field(default=None, max_length=160)
    line_block: str | None = Field(default=None, max_length=80)
    # Shop pin (see BusinessCreate). Sending all three nulls clears the pin.
    location_lat: float | None = Field(default=None, ge=-90, le=90)
    location_lng: float | None = Field(default=None, ge=-180, le=180)
    location_address: str | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def _location_complete(self):
        check_location_complete(self.location_lat, self.location_lng, self.location_address)
        return self

    @model_validator(mode="after")
    def _site_matches_position(self):
        # Skipped unless the client is editing the site: an update touching none of these fields must
        # not fail because the stored row predates the columns.
        if self.shop_position is None and self.market_name is None and self.street_name is None:
            return self
        market, street, _ = normalise_site(
            self.shop_position.value if self.shop_position else None, self.market_name, self.street_name
        )
        self.market_name, self.street_name = market, street
        self.line_block = (self.line_block or "").strip() or None
        return self


    @model_validator(mode="before")
    @classmethod
    def _reject_derived_signals(cls, data):
        # Refusing beats ignoring: ignoring keeps the data honest but leaves the client
        # believing its write landed, which is how this class of drift goes unnoticed.
        # A 422 naming the columns and the events that set them is the cheaper surprise.
        if isinstance(data, dict):
            moved = [field for field in STOREFRONT_FIELDS if field in data]
            if moved:
                # These are not forbidden values, they are forbidden *here*. Naming the route
                # is the difference between a client that fixes itself and one that files a bug.
                raise ValueError(
                    "These describe the shop's public identity and belong on "
                    "PATCH /businesses/{business_id}/storefront, which only the owner may "
                    "write: " + ", ".join(moved) + "."
                )
            present = [field for field in DERIVED_SIGNAL_FIELDS if field in data]
            if present:
                raise ValueError(
                    "Derived by the server from real events, not settable here: "
                    + ", ".join(present)
                    + ". Hire an employee or create a branch instead; these are accepted "
                    "when the business is created."
                )
        return data


class BranchCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    state: str | None = Field(default=None, max_length=60)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    operating_hours: dict[str, Any] | None = None


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    business_id: str
    name: str
    is_headquarters: bool
    country_code: str
    state: str | None
    city: str | None
    address: str | None
    phone: str | None
    operating_hours: dict[str, Any] | None
    is_active: bool
    created_at: datetime


class BusinessAccessOut(BaseModel):
    """What the caller is allowed to do inside one business, as the server sees it.

    Added for the AI assistant service, which forwards a user token and must not guess: the whole point is
    that *this* endpoint answers "which shop is this, and what is my role there", so a client never
    re-implements the permission table and never trusts a role it read from a cached profile. A second copy
    of that mapping is how an assistant starts answering stock questions for a cashier who was never granted
    them — and the copy drifts from the original the first time a role is edited.

    `permissions` is the resolved set for this membership (an owner gets the full registry, matching
    `require_business_access`), and `branch_pin` is where the caller is confined to, which is a separate
    axis from what they may do: permissions say *what*, the pin says *where*.
    """

    model_config = ConfigDict(from_attributes=True)

    business_id: str
    business_name: str
    user_id: str
    role_name: str
    is_owner: bool
    permissions: list[str]
    branch_id: str | None
    branch_pin: str | None
    # The business's own timezone, so a caller computing "today" uses the shop's day, not the server's.
    timezone: str


class BusinessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    seller_code: str
    name: str
    category: str
    operating_type: str
    description: str | None
    country_code: str
    state: str | None
    city: str | None
    address: str | None
    phone: str | None
    email: str | None
    operating_hours: dict[str, Any] | None
    bank_names: list[str] | None
    has_employees: bool
    employees_have_phones: bool | None
    has_multiple_branches: bool
    uses_existing_software: bool | None
    existing_software_name: str | None
    shop_position: str | None = None
    market_name: str | None = None
    street_name: str | None = None
    line_block: str | None = None
    location_lat: float | None = None
    location_lng: float | None = None
    location_address: str | None = None
    currency: str
    timezone: str
    verification_status: VerificationStatus
    is_active: bool
    created_at: datetime


class OnboardingStatusOut(BaseModel):
    business_id: str
    completed_steps: list[str]
    remaining_steps: list[str]
    completion_percentage: int


# ------------------------------------------------------- employees / roles ----
#
# The write models are deliberately small. There is no `is_owner` and no `permissions` on an
# employee payload: ownership is a column only `create_business()` sets, and an employee's
# permissions always come from the role they hold, so the API cannot express "a person with
# these bespoke rights". If either were accepted here, the staff list would stop being a
# truthful answer to "what can this person do?".


class EmployeeOut(BaseModel):
    membership_id: str
    user_id: str
    full_name: str | None
    phone: str | None
    email: str | None
    role_id: str
    role_name: str | None
    role_is_system: bool
    permissions: list[str]
    branch_id: str | None
    branch_name: str | None
    is_owner: bool
    is_active: bool
    # Employment and account status are separate facts: a resigned cashier and a cashier
    # whose login we suspended are different rows in the audit trail.
    account_active: bool
    phone_verified: bool
    joined_at: datetime


class EmployeeCreate(BaseModel):
    """Add an existing account to the business.

    Phone is matched after normalisation, so the owner can paste "0803 123 4567" and reach
    the account that registered as "+238031234567".
    """

    role_id: str
    phone: str | None = Field(default=None, min_length=7, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    branch_id: str | None = None


class EmployeeUpdate(BaseModel):
    role_id: str | None = None
    branch_id: str | None = None
    is_active: bool | None = None


class EmployeeDeactivateRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class RoleOut(BaseModel):
    id: str
    name: str
    permissions: list[str]
    is_system: bool
    employee_count: int
    ever_held_by: int
    # Mirrors `is_system` from the client's point of view: the app uses this to grey out the
    # edit control rather than letting the owner hit a 409 after filling in the form.
    editable: bool
    created_at: datetime


class RoleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    permissions: list[str] = Field(default_factory=list, max_length=64)


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    permissions: list[str] | None = Field(default=None, max_length=64)


# --------------------------------------------------------- storefront ----
#
# The shop as a buyer sees it. Written only by the owner (deps.require_business_access with
# owner_only=True), read by anyone with access to the business. Nothing in here is derived from
# the signed-in user's profile: a cashier changing their own display name must not be able to
# move the shop's name, and the two are separate rows with separate routes to keep it that way.


def _clean_url(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    if not trimmed:
        return None
    if not trimmed.lower().startswith(("https://", "http://")):
        raise ValueError(f"{field} must be an http(s) URL.")
    if len(trimmed) > 512:
        raise ValueError(f"{field} must be 512 characters or fewer.")
    return trimmed


class StorefrontOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    business_id: str
    name: str
    description: str | None
    logo_url: str | None
    cover_image_url: str | None
    tagline: str | None
    announcement: str | None
    is_discoverable: bool
    social_links: dict[str, Any] | None
    contact_phone: str | None
    contact_email: str | None
    contact_whatsapp: str | None
    country_code: str
    state: str | None
    city: str | None
    address: str | None
    operating_hours: dict[str, Any] | None
    verification_status: VerificationStatus
    storefront_updated_at: datetime | None
    storefront_updated_by: str | None


class StorefrontUpdate(BaseModel):
    """Every field is optional; a present null clears that field.

    There is no `is_active`, `verification_status`, `currency` or `timezone` here: those are the
    operating record and the platform's trust markers, not decoration the owner types into a
    form.
    """

    # Unknown keys are refused rather than dropped: `verification_status` and `is_active` are the
    # platform's trust markers, and a client that sends one needs to learn now that it cannot.
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    logo_url: str | None = Field(default=None, max_length=512)
    cover_image_url: str | None = Field(default=None, max_length=512)
    tagline: str | None = Field(default=None, max_length=160)
    announcement: str | None = Field(default=None, max_length=240)
    is_discoverable: bool | None = None
    social_links: dict[str, str] | None = Field(default=None, max_length=8)
    contact_phone: str | None = Field(default=None, max_length=20)
    contact_email: str | None = Field(default=None, max_length=255)
    contact_whatsapp: str | None = Field(default=None, max_length=20)
    operating_hours: dict[str, Any] | None = None

    @field_validator("logo_url", "cover_image_url")
    @classmethod
    def _urls(cls, value, info):
        try:
            return _clean_url(value, info.field_name)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("social_links")
    @classmethod
    def _social(cls, value):
        if value is None:
            return None
        cleaned: dict[str, str] = {}
        for key, url in value.items():
            name = str(key).strip().lower()
            if not name or len(name) > 20:
                raise ValueError("social_links keys must be 1-20 characters.")
            _clean_url(str(url), f"social_links.{name}")
            cleaned[name] = str(url).strip()
        return cleaned

    @field_validator("contact_email")
    @classmethod
    def _lower_email(cls, value):
        # Same expression auth already uses, so the shop's contact address and an account
        # address cannot disagree about what an email address is.
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if not _EMAIL_RE.fullmatch(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned
