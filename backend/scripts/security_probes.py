#!/usr/bin/env python
"""Boot a real production-mode server and probe the guards over HTTP.

    python scripts/security_probes.py      (run from backend/)

Uses a throwaway SQLite database, keyset and secret. Exit 1 on any failure.
"""

import os
import secrets
import subprocess
import sys
import tempfile
import time

import httpx

PORT = "8765"
BASE = f"http://127.0.0.1:{PORT}"


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        env = {
            **os.environ,
            "APP_ENV": "development",
            "DATABASE_URL": f"sqlite+aiosqlite:///{tmp}/probe.db",
            "JWT_KEYSET_DIR": f"{tmp}/jwt",
            "SECRET_KEY": secrets.token_urlsafe(48),
            "REDIS_URL": "",
            "SMS_PROVIDER_URL": "",
            "SMS_PROVIDER_API_KEY": "",
        }
        subprocess.run([sys.executable, "scripts/jwt_keys.py", "rotate"], env=env, check=True)
        # Production does not create tables itself: migrate as a deployment would.
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)
        env["APP_ENV"] = "production"
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", PORT], env=env
        )
        try:
            for _ in range(100):
                try:
                    httpx.get(f"{BASE}/health")
                    break
                except httpx.HTTPError:
                    time.sleep(0.2)
            return probe()
        finally:
            server.terminate()
            server.wait(timeout=10)


def probe() -> int:
    api = f"{BASE}/api/v1"
    health = httpx.get(f"{BASE}/health")
    reset = httpx.post(
        f"{api}/auth/password/reset", json={"identifier": "a@b.ng", "identifier_type": "email"}
    )
    login = {"phone_or_email": "nobody@e.ng", "password": "Wrong-pass-1"}
    attempts = [httpx.post(f"{api}/auth/login", json=login).status_code for _ in range(6)]
    checks = {
        "health is up": health.status_code == 200,
        "API docs are off": httpx.get(f"{BASE}/openapi.json").status_code == 404,
        "undeliverable reset fails without a token": reset.status_code == 503
        and "reset_token" not in reset.text,
        "codes need a session": httpx.post(
            f"{api}/me/invitations/code/preview", json={"code": "AAAA-BBBB-CCCC"}
        ).status_code == 401,
        "injection pattern is refused": httpx.get(
            f"{api}/invitations/x", params={"q": "<script>"}
        ).status_code == 400,
        "repeated bad logins lock": attempts[:5] == [401] * 5 and attempts[5] == 429,
    }
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
