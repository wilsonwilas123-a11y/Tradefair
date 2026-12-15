#!/usr/bin/env python
"""Manage the JWT signing keyset (RS256).

    python scripts/jwt_keys.py list
    python scripts/jwt_keys.py rotate
    python scripts/jwt_keys.py revoke --kid <kid>
    python scripts/jwt_keys.py jwks

Reads JWT_KEYSET_DIR / APP_ENV from the same Settings the app uses, so a keyset
created here is exactly what the app loads. Private keys stay in the keyset
directory (a mounted secret in production) and are never printed, never
committed, and never served — `jwks` prints public material only.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from backend/

from app.core.config import get_settings  # noqa: E402
from app.core.keys import get_keyset  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["list", "rotate", "revoke", "jwks"])
    parser.add_argument("--kid", help="key id to revoke")
    args = parser.parse_args()

    settings = get_settings()
    directory = Path(settings.JWT_KEYSET_DIR or Path("keys/jwt"))
    keyset = get_keyset()

    if args.command == "rotate":
        if settings.APP_ENV.lower() in ("production", "prod"):
            print(
                "Refusing to rotate from the CLI against a production keyset directory "
                f"({directory}). Run this from your secure bastion, then verify "
                "/.well-known/jwks.json shows the new active_kid.",
                file=sys.stderr,
            )
            return 2
        key = keyset.rotate()
        print(f"rotated: new active kid = {key.kid}")
        print(f"previous keys remain trusted until their not_after; directory: {directory}")
        return 0

    if args.command == "revoke":
        if not args.kid:
            parser.error("revoke requires --kid")
        ok = keyset.revoke(args.kid)
        print(f"{'revoked' if ok else 'unknown kid'}: {args.kid}")
        return 0 if ok else 1

    keyset.load()
    if args.command == "jwks":
        print(json.dumps(keyset.jwks(), indent=2))
        return 0

    doc = keyset.jwks()
    print(f"keyset directory : {directory}")
    print(f"active kid       : {doc['active_kid']}")
    print(f"trusted keys     : {len(doc['keys'])}")
    for entry in doc["keys"]:
        marker = "active" if entry["kid"] == doc["active_kid"] else "rotated-out"
        print(f"  - {entry['kid']}  [{marker}]  (public only; alg={entry['alg']})")
    private = sorted(p.name for p in directory.glob("private_*.pem"))
    print(f"private files    : {len(private)} (kept local: {', '.join(private) or 'none'})")
    print("never commit private_*.pem and never serve it over the JWKS endpoint")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
