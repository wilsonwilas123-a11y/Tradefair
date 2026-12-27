#!/usr/bin/env python3
"""Live security smoke test for the beta build.

Boots the real backend on a throwaway database (seeded by scripts/seed_beta.py
with the 7 beta accounts), then probes it over HTTP: authentication, lockout,
token tampering, SQL injection resistance, mass assignment, IDOR/tenant
isolation, payout step-up enforcement, webhook signature verification, and
withdrawal balance guards. Every probe prints PASS/FAIL; exit 1 on any FAIL.

This complements — does not replace — the pytest adversarial suites, which
cover the deeper cases (attestation clones, signing replays, PoW, maze...).

Run: scripts/run_security_smoke.sh   (or backend/.venv/bin/python this file)
"""

import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
DB_PATH = Path("/tmp/tf_security_smoke.db")
LOG_PATH = Path("/tmp/tf_security_smoke_server.log")
BASE = "http://127.0.0.1:8137/api/v1"
PASSWORD = "BetaTest123!"
SELLER1, SELLER2, BUYER1, BUYER2 = "08099990001", "08099990002", "08099990004", "08099990005"

RESULTS: list[tuple[str, bool, str]] = []


class _PaystackStub(BaseHTTPRequestHandler):
    """Minimal Paystack stand-in: the sandbox cannot reach api.paystack.co,
    and the beta key is fake, so payout/withdrawal probes run against this
    local stub (same response shapes the pytest fakes use)."""

    def log_message(self, *args):  # silence request logging
        pass

    def _reply(self, data: dict) -> None:
        body = json.dumps({"status": True, "data": data}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = {}
        if self.path == "/subaccount":
            acct = str(payload.get("account_number", "0000"))
            self._reply({"subaccount_code": f"ACCT_{acct[-4:]}",
                         "settlement_bank": "Access Bank", "account_name": "BETA TESTER"})
        elif self.path == "/transfer/recipient":
            self._reply({"recipient_code": "RCP_smoke"})
        elif self.path == "/transfer":
            self._reply({"transfer_code": "TRF_smoke", "reference": payload.get("reference", "")})
        else:
            self._reply({})

    def do_GET(self) -> None:
        self._reply({"account_name": "BETA TESTER"})


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail and not ok else ""))


def load_testing_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for line in (ROOT / "testing.env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def db() -> sqlite3.Connection:
    return sqlite3.connect(str(DB_PATH))


def business_id_for(phone: str) -> str:
    row = db().execute(
        "SELECT b.id FROM businesses b JOIN users u ON u.id = b.owner_id WHERE u.phone = ?",
        (f"+234{phone[1:]}",)).fetchone()
    assert row, phone
    return row[0]


def age_stepups(phone: str) -> None:
    conn = db()
    conn.execute(
        "UPDATE payout_stepups SET created_at = datetime('now', '-180 seconds') "
        "WHERE user_id = (SELECT id FROM users WHERE phone = ?)", (f"+234{phone[1:]}",))
    conn.commit()
    conn.close()


def last_otp() -> str | None:
    if not LOG_PATH.exists():
        return None
    codes = re.findall(r"use code (\d{6})", LOG_PATH.read_text(errors="ignore"))
    return codes[-1] if codes else None


def login(phone: str, password: str = PASSWORD) -> tuple[int, dict]:
    r = httpx.post(f"{BASE}/auth/login", json={"phone_or_email": phone, "password": password}, timeout=15)
    return r.status_code, r.json()


def token_for(phone: str) -> str:
    status, body = login(phone)
    assert status == 200, (phone, body)
    return body["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def request_code(phone: str, token: str, biz: str, purpose: str = "payout_change") -> str:
    age_stepups(phone)
    r = httpx.post(f"{BASE}/businesses/{biz}/payout-account/step-up", headers=auth(token),
                   json={"purpose": purpose}, timeout=15)
    assert r.status_code == 200, r.text
    code = last_otp()
    assert code, "no OTP found in server log"
    return code


def main() -> int:
    env = dict(os.environ)
    env.update(load_testing_env())
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB_PATH}"
    env["PAYSTACK_BASE_URL"] = "http://127.0.0.1:8139"
    env["TF_SEED_ALLOW_WIPE"] = "1"
    DB_PATH.unlink(missing_ok=True)
    LOG_PATH.unlink(missing_ok=True)
    py = str(BACKEND / ".venv" / "bin" / "python")

    seed = subprocess.run([py, str(ROOT / "scripts" / "seed_beta.py")], cwd=BACKEND,
                          env=env, capture_output=True, text=True, timeout=300)
    if seed.returncode != 0:
        print(seed.stdout[-2000:], seed.stderr[-2000:])
        check("seed beta accounts", False)
        return 1
    check("seed beta accounts", True)

    sys.path.insert(0, str(BACKEND))
    os.environ.update(env)
    from app.core.config import get_settings

    max_attempts = get_settings().LOGIN_MAX_FAILED_ATTEMPTS

    stub = ThreadingHTTPServer(("127.0.0.1", 8139), _PaystackStub)
    threading.Thread(target=stub.serve_forever, daemon=True).start()

    log_file = open(LOG_PATH, "wb")
    server = subprocess.Popen(
        [py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8137"],
        cwd=BACKEND, env=env, stdout=log_file, stderr=subprocess.STDOUT)
    try:
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                httpx.get(f"{BASE}/auth/me", timeout=3)
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            check("server starts", False, "no response within 60s")
            return 1
        check("server starts", True)

        # 1. Unauthenticated access is refused.
        r = httpx.get(f"{BASE}/auth/me", timeout=10)
        check("unauthenticated /auth/me -> 401", r.status_code == 401, f"got {r.status_code}")

        # 2. Wrong password refused; correct password works.
        status, _ = login(BUYER1, "WrongPassword999")
        check("wrong password -> 401", status == 401, f"got {status}")
        buyer1 = token_for(BUYER1)
        check("correct password -> token", bool(buyer1))

        # 3. Tampered JWT refused.
        tampered = buyer1[:-4] + "AAAA"
        r = httpx.get(f"{BASE}/auth/me", headers=auth(tampered), timeout=10)
        check("tampered token -> 401", r.status_code == 401, f"got {r.status_code}")

        # 4. SQL-injection-shaped login neither authenticates nor 500s.
        status, _ = login("' OR '1'='1", "x")
        check("sqli login probe -> 401", status == 401, f"got {status}")

        # 5. Weak password registration refused.
        r = httpx.post(f"{BASE}/auth/register", timeout=10, json={
            "phone": "08099990099", "email": "weak@tradefair.test", "full_name": "Weak Pass",
            "password": "123", "country_code": "NG", "date_of_birth": "1990-01-01",
            "terms_accepted": True, "privacy_accepted": True})
        check("weak password register -> 422", r.status_code == 422, f"got {r.status_code} {r.text[:120]}")

        # 6. Mass assignment: is_admin cannot be self-granted.
        r = httpx.patch(f"{BASE}/auth/me", headers=auth(buyer1), json={"is_admin": True}, timeout=10)
        me = httpx.get(f"{BASE}/auth/me", headers=auth(buyer1), timeout=10).json()
        check("mass-assignment is_admin ignored", me.get("is_admin") in (False, None),
              f"patch={r.status_code} is_admin={me.get('is_admin')}")

        # 7. IDOR: a buyer cannot read another business's payments.
        biz1 = business_id_for(SELLER1)
        r = httpx.get(f"{BASE}/businesses/{biz1}/payments", headers=auth(buyer1), timeout=10)
        check("buyer reading seller payments -> 403/404", r.status_code in (403, 404), f"got {r.status_code}")

        # 8. Admin surface refuses non-admins.
        r = httpx.get(f"{BASE}/admin/dashboard", headers=auth(buyer1), timeout=10)
        check("buyer on admin dashboard -> 403", r.status_code == 403, f"got {r.status_code}")

        seller1 = token_for(SELLER1)
        seller2 = token_for(SELLER2)

        # 9. Cross-tenant payout write refused.
        r = httpx.put(f"{BASE}/businesses/{biz1}/payout-account", headers=auth(seller2), timeout=10,
                      json={"bank_code": "044", "account_number": "0123456789", "step_up_code": "123456"})
        check("cross-tenant payout PUT -> 403/404", r.status_code in (403, 404), f"got {r.status_code}")

        # 10. Payout change without any step-up code refused, account unchanged.
        r = httpx.put(f"{BASE}/businesses/{biz1}/payout-account", headers=auth(seller1), timeout=10,
                      json={"bank_code": "044", "account_number": "0123456789"})
        check("payout PUT without step-up -> 403", r.status_code == 403, f"got {r.status_code}")
        got = httpx.get(f"{BASE}/businesses/{biz1}/payout-account", headers=auth(seller1), timeout=10).json()
        check("payout account unchanged after refused PUT", got.get("configured") is False, str(got)[:120])

        # 11. Wrong step-up code refused.
        code = request_code(SELLER1, seller1, biz1)
        wrong = "000000" if code != "000000" else "111111"
        r = httpx.put(f"{BASE}/businesses/{biz1}/payout-account", headers=auth(seller1), timeout=10,
                      json={"bank_code": "044", "account_number": "0123456789", "step_up_code": wrong})
        check("payout PUT wrong code -> 403", r.status_code == 403, f"got {r.status_code}")

        # 12. Forged Paystack webhook signature refused.
        r = httpx.post(f"{BASE}/webhooks/paystack", timeout=10,
                       content=json.dumps({"event": "charge.success", "data": {"reference": "TFP-x"}}).encode(),
                       headers={"x-paystack-signature": "0" * 128, "content-type": "application/json"})
        check("forged webhook signature -> 401", r.status_code == 401, f"got {r.status_code}")

        # 13. Withdrawal above the (zero) remit balance refused after setup.
        code = request_code(SELLER1, seller1, biz1)
        r = httpx.put(f"{BASE}/businesses/{biz1}/payout-account", headers=auth(seller1), timeout=10,
                      json={"bank_code": "044", "account_number": "0123456789", "step_up_code": code})
        check("payout PUT with valid code -> 200 pending", r.status_code == 200, f"got {r.status_code} {r.text[:160]}")
        conn = db()
        conn.execute("UPDATE payout_accounts SET hold_until = datetime('now', '-60 seconds') WHERE business_id = ?", (biz1,))
        conn.commit()
        httpx.get(f"{BASE}/businesses/{biz1}/payout-account", headers=auth(seller1), timeout=10)  # promotes
        wcode = request_code(SELLER1, seller1, biz1, purpose="withdrawal")
        r = httpx.post(f"{BASE}/businesses/{biz1}/withdrawals", headers=auth(seller1), timeout=10,
                       json={"amount_minor": 5_000_000, "account_number": "0123456789", "step_up_code": wcode})
        check("withdrawal over balance -> 409", r.status_code == 409, f"got {r.status_code} {r.text[:160]}")

        # 14. Step-up refused for an unverified phone.
        conn = db()
        conn.execute("UPDATE users SET is_phone_verified = 0 WHERE phone = ?", (f"+234{SELLER2[1:]}",))
        conn.commit()
        r = httpx.post(f"{BASE}/businesses/{business_id_for(SELLER2)}/payout-account/step-up",
                       headers=auth(seller2), json={}, timeout=10)
        check("step-up with unverified phone -> 403", r.status_code == 403, f"got {r.status_code}")

        # 15. Repeated login failures lock the identifier out.
        locked = False
        for _ in range(max_attempts + 2):
            status, _ = login(BUYER2, "WrongPassword999")
            if status == 429:
                locked = True
                break
        status_after, _ = login(BUYER2)  # correct password must now also be refused
        check("login lockout after repeated failures", locked or status_after in (401, 429),
              f"locked={locked} correct-after={status_after} (threshold={max_attempts})")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        log_file.close()
        stub.shutdown()

    passed = sum(1 for _n, ok, _d in RESULTS if ok)
    print(f"\n{passed}/{len(RESULTS)} probes passed")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
