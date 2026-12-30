"""Admin-only CLI: read encrypted audit records back to plaintext.

Run on the ADMIN machine, never on the public API host. Needs a read-only
database role (SELECT on audit_log) and the matching key:

  asymmetric records: AUDIT_LOG_PRIVATE_KEY (hex) in the environment
  symmetric records:  AUDIT_LOG_FERNET_KEY in the environment

  python -m scripts.decrypt_audit_log --db-url "$ADMIN_DB_URL" [--type bot_hit] [--limit 100]
  python -m scripts.decrypt_audit_log --keygen          # new asymmetric keypair (run offline)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.audit_crypto import decrypt_record, generate_asymmetric_keypair


async def _run(args: argparse.Namespace) -> int:
    from app.modules.admin.models import AuditLog

    engine = create_async_engine(args.db_url)
    Session = sessionmaker(engine, class_=AsyncSession)
    private_hex = os.environ.get("AUDIT_LOG_PRIVATE_KEY")
    fernet = os.environ.get("AUDIT_LOG_FERNET_KEY")
    async with Session() as db:
        q = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(args.limit)
        if args.type:
            q = q.where(AuditLog.event_type == args.type)
        rows = (await db.scalars(q)).all()
    failures = 0
    for row in rows:
        try:
            record = decrypt_record(row.mode, row.ciphertext,
                                    private_key_hex=private_hex, fernet_key=fernet)
        except Exception as exc:  # noqa: BLE001 - report and keep going
            failures += 1
            record = {"error": str(exc)}
        print(json.dumps({"id": row.id, "type": row.event_type,
                          "created_at": row.created_at.isoformat(), **record},
                         ensure_ascii=False))
    await engine.dispose()
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db-url", help="admin (SELECT-only) database URL")
    parser.add_argument("--type", choices=["bot_hit", "honeypot_trigger", "rate_limit_ban"])
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--keygen", action="store_true", help="print a new asymmetric keypair and exit")
    args = parser.parse_args()
    if args.keygen:
        private_hex, public_hex = generate_asymmetric_keypair()
        print(f"AUDIT_LOG_PRIVATE_KEY={private_hex}   # keep offline, admin only")
        print(f"AUDIT_LOG_PUBLIC_KEY={public_hex}    # deploy to the public API")
        return 0
    if not args.db_url:
        parser.error("--db-url is required")
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
