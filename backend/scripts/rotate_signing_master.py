#!/usr/bin/env python
"""Rotate the request-signing master secret (the server key behind "the lock").

    python scripts/rotate_signing_master.py            # add the next kid (vN+1)
    python scripts/rotate_signing_master.py --drop v1  # add next kid, drop v1

Prints the new REQUEST_SIGNING_MASTER_SECRETS JSON for your env/secrets
manager plus the rollout steps. The fresh master is generated with
`secrets.token_hex(32)` (256 bits of OS randomness) on every run — never
reuse, never invent one by hand.

Rollout (zero downtime; see docs/ATTESTATION_AND_SIGNING.md):
  1. Deploy with the printed map, REQUEST_SIGNING_CURRENT_KID unchanged.
     Old locks keep verifying under their kid.
  2. Set REQUEST_SIGNING_CURRENT_KID=<new kid> and deploy/restart.
     New logins and refreshes (≤30 min later) carry locks under the new
     master; each refresh also re-binds the lock to the new access token.
  3. After the overlap window (≥ max refresh-token age if you want every
     device migrated by refresh alone), re-run with --drop <old kid> and
     deploy the result. Devices still holding an old-kid lock fail
     signature verification once, refresh (bootstrap-exempt), receive a
     new-kid lock, and retry — self-healing, no forced re-login.

Emergency (suspected master leak): skip step 1's grace — deploy the new
map WITHOUT the leaked kid and with current=<new kid> in one go. Every
lock under the leaked master dies immediately; clients refresh into
fresh locks on their next request.
"""

import argparse
import json
import re
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from backend/

from app.core.config import get_settings  # noqa: E402

_KID_RE = re.compile(r"^v(\d+)$")


def parse_map(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {str(k): str(v) for k, v in parsed.items() if str(v).strip()}


def next_kid(mapping: dict[str, str]) -> str:
    """Highest existing vN + 1. With no versioned kids configured, v1 is
    the implicit legacy master (env/SECRET_KEY fallback), so rotation
    starts at v2. Never reuses a number, even if the highest kid is
    being dropped in the same run."""
    highest = 1
    for kid in mapping:
        match = _KID_RE.match(kid)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"v{highest + 1}"


def rotate(raw: str | None, *, drop: list[str] | None = None) -> tuple[dict[str, str], str]:
    """Pure core (unit-tested): current map + fresh random master under
    the next kid, minus any kids being retired."""
    mapping = parse_map(raw)
    new_kid = next_kid(mapping)
    for kid in drop or []:
        mapping.pop(kid, None)
    mapping[new_kid] = secrets.token_hex(32)
    return mapping, new_kid


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drop", help="comma-separated kid(s) to retire in the same deploy, e.g. v1")
    args = parser.parse_args()

    settings = get_settings()
    drop = [k.strip() for k in (args.drop or "").split(",") if k.strip()]
    mapping, new_kid = rotate(settings.REQUEST_SIGNING_MASTER_SECRETS, drop=drop)

    print("REQUEST_SIGNING_MASTER_SECRETS:")
    print(json.dumps(mapping, indent=2, sort_keys=True))
    current = settings.REQUEST_SIGNING_CURRENT_KID or "(newest configured kid)"
    print()
    print(f"New master kid: {new_kid}   (current before this change: {current})")
    print("Rollout:")
    print("  1. Put the JSON above in the server env/secrets, current kid unchanged; deploy.")
    print(f"  2. Set REQUEST_SIGNING_CURRENT_KID={new_kid}; deploy/restart.")
    if drop:
        print(f"  3. Retired in this same map: {', '.join(drop)} — devices on those locks")
        print("     fail once, refresh into a new-kid lock, and retry (self-healing).")
    else:
        print(f"  3. After the overlap window, re-run with --drop <old kid> and deploy.")
    print("Emergency (master leak): deploy the new map without the leaked kid and")
    print(f"REQUEST_SIGNING_CURRENT_KID={new_kid} in one step — old locks die at once.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
