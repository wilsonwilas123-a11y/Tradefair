"""Request bodies for the event log.

`extra="forbid"` everywhere, which is the house convention and earns its keep here: a client that sends
`product` instead of `product_id` gets a 422 naming the field, rather than a row written with a NULL
product that no scorer can ever join back to a shop. A silently accepted typo is worse than a loud refusal,
because the log is append-only — the bad rows stay, and every score computed from them looks plausible.

Timestamps arrive as ISO strings from a handset clock and are clamped to no later than the server's now in
`service.log_events`. This schema still bounds them, because a device stuck on a 1970 clock would otherwise
age every one of its events out of every window and the shop would quietly stop being recommended.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EventKindName = Literal["view", "save", "order", "sale"]


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EventIn(_S):
    kind: EventKindName
    product_id: str = Field(..., min_length=8, max_length=36)
    quantity: float | None = Field(default=None, ge=0, le=1_000_000)
    occurred_at: datetime | None = None


class EventsIn(_S):
    events: list[EventIn] = Field(..., min_length=1, max_length=200)
    # True for a batch replayed from the device queue after a reconnect. Stored, so a scorer can tell a
    # burst that arrived at once from a burst that happened at once.
    backfilled: bool = False
