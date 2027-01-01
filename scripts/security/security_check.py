#!/usr/bin/env python3
"""TradeFair defence check for a DISPOSABLE local backend (standard library only).

Before running
- Start the backend on a throwaway database, for example:
    DATABASE_URL=sqlite+aiosqlite:////tmp/tf-security.db MAZE_ENABLED=false uvicorn ...
  Never point this at a database with real data. Seeding or tests can wipe it.
- Set TF_DISPOSABLE_DB=yes to confirm that. The script refuses to run without it.
- Set TF_TEST_A_EMAIL / TF_TEST_A_PASSWORD and TF_TEST_B_EMAIL / TF_TEST_B_PASSWORD.
  Account B should own data. Account A should not.

Limits
- A limited automated check. It cannot prove the app is secure.
- Records are changed only when the script created them (config "fixtures").
- Anything not testable is INCONCLUSIVE, with the reason.
- The protection named for each test is inferred from the status code, not read from the code.
- If maze_enabled is true in config, a 401 may be a decoy. PASS results are then downgraded
  to INCONCLUSIVE. A FINDING is still real, because decoys never return 2xx.

Exit codes: 0 no finding, 1 finding, 2 refused, 3 setup failed.
"""
import base64, collections, hashlib, hmac, http.client, ipaddress, json, os, re, secrets
import socket, sys, time, urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NIL = "00000000-0000-0000-0000-000000000000"
MAX_PER_TEST, PAUSE = 200, 0.1
PACE_WINDOW, PACE_MAX = 60.0, 80   # stay under the default 100 requests/60 s limiter
# Non-GET requests to these are never sent: they may message people or move money.
DENY = re.compile(r"otp|sms|e-?mail|forgot|reset|verif|regist|signup|oauth|google|apple|paystack|"
                  r"opay|stripe|checkout|initiali[sz]e|payout|withdraw|transfer|refund|charge|"
                  r"invite|send|notif|remind|share|/ai(/|$)", re.I)
METHODS = ("get", "post", "put", "patch", "delete")


def load(name, default):
    p = HERE / name
    return {**default, **json.loads(p.read_text())} if p.exists() else default


SCOPE = load("scope.json", {"hosts": ["127.0.0.1", "localhost"], "ports": [8000]})
CFG = load("config.json", {
    "login_path": "/api/v1/auth/login", "email_field": "phone_or_email", "password_field": "password",
    "login_extra": {}, "token_field": "access_token", "logout_path": "/api/v1/auth/logout",
    "public_path": "/api/v1/marketplace/categories", "ai_port": None,
    "maze_enabled": False, "webhook_tests": False,
    "fixtures": [],           # [{"name","create_path","body","item_path":"/x/{id}","update_body"}]
    "staff_owner_routes": [],  # GET paths that account B (set up as staff) must NOT reach
    "signed_get_path": None, "signature_header": None,
})
MAZE_ON = bool(CFG["maze_enabled"])

# Fill in from backend/app/core/request_signing.py. Signature:
#   def SIGNER(method, path, body_bytes, token, timestamp:int, nonce:str) -> dict of headers
SIGNER = None


def refuse(msg):
    print("REFUSED:", msg)
    sys.exit(2)


def check_target(url):
    u = urllib.parse.urlsplit(url)
    host, port = u.hostname, u.port or 80
    if u.scheme != "http" or u.username or u.path not in ("", "/"):
        refuse("target must look like http://host:port")
    if host not in SCOPE["hosts"] or port not in SCOPE["ports"]:
        refuse(f"{host}:{port} is not in scope.json")
    try:
        ips = [a[4][0] for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except OSError:
        refuse("cannot resolve host")
    for ip in ips:
        a = ipaddress.ip_address(ip.split("%")[0])
        if not (a.is_loopback or a.is_private):
            refuse(f"{host} resolves to a public address")
    ips.sort(key=lambda i: ":" in i)  # prefer IPv4
    return host, port, ips[0]


class Resp:
    def __init__(self, method, path, sent, status=None, headers=None, text="", error=""):
        self.method, self.path, self.sent = method, path, sent
        self.status, self.headers, self.text, self.error = status, headers or {}, text, error

    def json(self):
        try:
            return json.loads(self.text)
        except ValueError:
            return None


class Client:
    def __init__(self, url):
        self.host, self.port, self.ip = check_target(url)
        self.counts, self.templates = {}, []
        self.recent = collections.deque()  # send times, for pacing

    def allowed(self, path):
        p = path.split("?")[0]
        if p.startswith("/api/v1/") or p in ("/openapi.json", "/docs"):
            return True
        return any(re.fullmatch(re.sub(r"\\\{[^}]*\\\}", "[^/]+", re.escape(t)), p)
                   for t in self.templates)

    def _pace(self):
        """Wait so that no more than PACE_MAX requests go out in any PACE_WINDOW seconds."""
        while True:
            now = time.monotonic()
            while self.recent and now - self.recent[0] >= PACE_WINDOW:
                self.recent.popleft()
            if len(self.recent) < PACE_MAX:
                self.recent.append(now)
                return
            time.sleep(PACE_WINDOW - (now - self.recent[0]) + 0.05)

    def send(self, test, method, path, body=None, token=None, headers=None, timeout=3.0, paced=True):
        h = {"Host": f"{self.host}:{self.port}", "Accept": "application/json", **(headers or {})}
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        if body is not None:
            h.setdefault("Content-Type", "application/json")
        if token:
            h["Authorization"] = "Bearer " + token
        if not self.allowed(path):
            return Resp(method, path, h, error="path not permitted")
        if self.counts.get(test, 0) >= MAX_PER_TEST:
            return Resp(method, path, h, error="request cap reached")
        self.counts[test] = self.counts.get(test, 0) + 1
        if paced:
            self._pace()
        else:
            self.recent.append(time.monotonic())
        time.sleep(PAUSE)
        conn = http.client.HTTPConnection(self.ip, self.port, timeout=timeout)  # no redirects/proxy
        try:
            conn.request(method, path, body=body, headers=h)
            r = conn.getresponse()
            return Resp(method, path, h, r.status, {k.lower(): v for k, v in r.getheaders()},
                        r.read(2_000_000).decode("utf-8", "replace"))
        except (OSError, http.client.HTTPException) as e:
            return Resp(method, path, h, error=type(e).__name__)
        finally:
            conn.close()


RESULTS, SECRETS = [], []


def redact(s):
    for v in SECRETS:
        if v:
            s = s.replace(v, "[REDACTED]")
    s = re.sub(r"eyJ[\w-]*\.[\w-]*\.[\w-]*", "[TOKEN]", s)
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[EMAIL]", s)
    s = re.sub(r'(?i)("[^"]*(token|secret|password|otp|pin|key|signature)[^"]*"\s*:\s*)"[^"]*"',
               r'\1"[REDACTED]"', s)
    return re.sub(r"[A-Za-z0-9_+/=-]{40,}", "[LONG]", s)


def record(tid, area, result, prot, note, r=None, sev=None, fix=""):
    RESULTS.append(dict(id=tid, area=area, result=result, prot=prot, note=redact(note),
                        r=r, sev=sev, fix=fix))


def protection(status):
    return {401: "auth/signature check", 403: "authorization/signature/challenge",
            404: "object scoping or no route", 413: "body size limit",
            422: "input validation", 423: "lockout", 429: "rate limit",
            400: "input/signature validation", 405: "method not allowed"}.get(status, "none observed")


def judge(tid, area, r, safe, sev, fix, note="", bad=None):
    """safe: statuses meaning protected. bad: finding predicate (default any 2xx)."""
    bad = bad or (lambda x: 200 <= x.status < 300)
    if r.status is None:
        record(tid, area, "INCONCLUSIVE", "-", r.error)
    elif bad(r):
        # A decoy only ever copies a 401/403 of a real route, so a 2xx here is real.
        record(tid, area, "FINDING", "none observed", f"{note} got {r.status}", r, sev, fix)
    elif r.status in safe:
        if MAZE_ON:
            record(tid, area, "INCONCLUSIVE", "maze on: may be a decoy",
                   f"{note} got {r.status}; rerun with maze_enabled=false to confirm")
        else:
            record(tid, area, "PASS", protection(r.status), f"{note} got {r.status}")
    else:
        record(tid, area, "INCONCLUSIVE", protection(r.status), f"{note} unexpected {r.status}")


def skip(tid, area, why):
    record(tid, area, "INCONCLUSIVE", "-", why)


def login(c, email, password, test="setup"):
    body = {**CFG["login_extra"], CFG["email_field"]: email, CFG["password_field"]: password}
    r = c.send(test, "POST", CFG["login_path"], body, timeout=10)
    data = r.json() if isinstance(r.json(), dict) else {}
    tok = data.get(CFG["token_field"]) or (data.get("data") or {}).get(CFG["token_field"])
    if tok:
        SECRETS.append(tok)
    return tok, r


def fill(path, value=NIL):
    return re.sub(r"\{[^}]*\}", urllib.parse.quote(str(value), safe=""), path)


def operations(spec):
    for path, item in spec.get("paths", {}).items():
        for m, op in item.items():
            if m in METHODS:
                yield m.upper(), path, bool(op.get("security", spec.get("security")))


def test_auth(c, spec, probe, tok_a, creds_a):
    for m, path, secured in operations(spec):
        if not secured:
            continue
        tid, area = f"A1 {m} {path}", "no token"
        if m != "GET" and DENY.search(path):
            skip(tid, area, "not sent: could reach a third party or move money")
            continue
        # A malformed JSON body: no handler can act on it, even if auth is missing.
        body = b'{"' if m in ("POST", "PUT", "PATCH") else None
        r = c.send(tid, m, fill(path), body)
        judge(tid, area, r, (401, 403), "high",
              "Add the auth dependency to this route (module router.py).")

    parts = tok_a.split(".")
    if not probe or len(parts) != 3:
        skip("A2", "forged tokens", "no working protected GET, or token is not a JWT")
        return
    enc = lambda d: base64.urlsafe_b64encode(d).rstrip(b"=").decode()  # noqa: E731
    dec = lambda s: json.loads(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)))  # noqa: E731
    head, claims = dec(parts[0]), dec(parts[1])
    changed = enc(json.dumps({**claims, "sub": NIL}).encode())
    wrong = enc(hmac.new(secrets.token_bytes(32), f"{parts[0]}.{parts[1]}".encode(),
                         hashlib.sha256).digest())
    forged = {
        "alg-none": enc(json.dumps({**head, "alg": "none"}).encode()) + f".{parts[1]}.",
        "empty-signature": f"{parts[0]}.{parts[1]}.",
        "wrong-key": f"{parts[0]}.{parts[1]}.{wrong}",
        "changed-sub": f"{parts[0]}.{changed}.{parts[2]}",
    }
    expired = os.environ.get("TF_EXPIRED_TOKEN")
    if expired:
        SECRETS.append(expired)
        forged["expired"] = expired
    else:
        skip("A2 expired", "forged tokens", "set TF_EXPIRED_TOKEN to a genuine expired token")
    for name, t in forged.items():
        judge(f"A2 {name}", "forged tokens", c.send("A2", "GET", probe, token=t), (401,), "critical",
              "Verify signature, algorithm allowlist and exp in backend/app/core.")

    t, _ = login(c, *creds_a, test="A3")
    if not t or c.send("A3", "GET", probe, token=t).status != 200:
        skip("A3", "logout", "could not open a second session")
        return
    out = c.send("A3", "POST", CFG["logout_path"], token=t)
    if out.status not in (200, 204):
        skip("A3", "logout", f"logout returned {out.status}; check logout_path")
        return
    judge("A3", "logout", c.send("A3", "GET", probe, token=t), (401,), "high",
          "Check session revocation in the auth dependency.")


def find_ids(data):
    rows = data if isinstance(data, list) else next(
        (data[k] for k in ("items", "data", "results") if isinstance(data, dict)
         and isinstance(data.get(k), list)), [])
    return [str(x["id"]) for x in rows if isinstance(x, dict) and x.get("id")][:2]


def test_authz(c, spec, tok_a, tok_b):
    ops = list(operations(spec))
    owned = []  # (name, item_template, id, fixture or None)
    for f in CFG["fixtures"]:
        r = c.send("B-setup", "POST", f["create_path"], f["body"], tok_b)
        d = r.json() if isinstance(r.json(), dict) else {}
        i = d.get("id") or (d.get("data") or {}).get("id")
        if i:
            owned.append((f["name"], f["item_path"], str(i), f))
        else:
            skip(f"B-setup {f['name']}", "authz", f"create failed: {r.status or r.error}")
    # Read-only coverage: IDs from account B's own list endpoints that account A cannot see
    for m, path, secured in ops:
        if m == "GET" and secured and "{" not in path:
            ids = find_ids(c.send("B-discover", "GET", path, token=tok_b).json())
            mine = find_ids(c.send("B-discover", "GET", path, token=tok_a).json())
            for i in [x for x in ids if x not in mine]:
                pat = re.escape(path.rstrip("/")) + r"/\{[^/}]+\}(/[^{}]*)?"
                for m2, p2, _ in ops:
                    if m2 == "GET" and re.fullmatch(pat, p2):
                        owned.append((p2, p2, i, None))
    if not owned:
        skip("B1", "cross-account", "no account B records found; add fixtures in config.json")
    for name, item, oid, fx in owned:
        path = fill(item, oid)
        tid = f"B1 {name} {oid[:8]}"
        control = c.send(tid, "GET", path, token=tok_b)
        if control.status != 200:
            skip(tid, "cross-account read", f"control failed: B got {control.status}")
            continue
        r = c.send(tid, "GET", path, token=tok_a)
        leaked = r.status is not None and 200 <= r.status < 300 and oid in r.text
        judge(tid, "cross-account read", r, (403, 404), "critical" if leaked else "high",
              "Filter by the caller's business/user in the query (module service or router).")
        if not fx:
            continue
        for m in ("PATCH", "PUT", "DELETE"):  # script-created records only
            if not any(o[0] == m and o[1] == item for o in ops):
                continue
            if DENY.search(item):
                continue
            before = c.send(tid, "GET", path, token=tok_b)
            w = c.send(tid, m, path, None if m == "DELETE" else fx.get("update_body", {}), tok_a)
            after = c.send(tid, "GET", path, token=tok_b)
            altered = before.status == 200 and (after.status == 404 or
                      (after.status == 200 and after.json() != before.json()))
            judge(f"{tid} {m}", "cross-account write", w, (403, 404), "critical",
                  "Check ownership before writing.", "object changed;" if altered else "",
                  bad=lambda x: altered or 200 <= x.status < 300)
    if not CFG["staff_owner_routes"]:
        skip("B2", "staff escalation", "make B a staff member by hand, then set staff_owner_routes")
    for p in CFG["staff_owner_routes"]:
        judge(f"B2 {p}", "staff escalation", c.send("B2", "GET", p, token=tok_b), (403, 404),
              "high", "Require the owner role on this route.")
    skip("B3", "payout actions", "non-GET payout calls are never sent (could move money); "
         "test in backend unit tests with a mocked provider")


def test_input(c, tok_a):
    junk = f"nobody-{secrets.token_hex(6)}@example.invalid"
    routes = [(CFG["login_path"], None, {CFG["email_field"]: junk, CFG["password_field"]: "x"})]
    routes += [(f["create_path"], tok_a, f["body"]) for f in CFG["fixtures"]
               if not DENY.search(f["create_path"])]
    for path, tok, base in routes:
        def every(v):
            return {k: v for k in base}
        cases = {"malformed": b'{"a":', "wrong-type": every([1, {}]), "null-byte": every("a\x00b"),
                 "unicode": every("\u202e\uffff\U0001f4a5"), "long": every("A" * 100_000),
                 "oversized": b'{"a":"' + b"A" * 1_000_000 + b'"}'}
        for name, body in cases.items():
            tid = f"C1 {path} {name}"
            r = c.send(tid, "POST", path, body, tok, timeout=10)

            def trace(x):
                return x.status >= 500 or "Traceback (most recent" in x.text or 'File "/' in x.text
            judge(tid, "input", r, (200, 201, 400, 401, 403, 413, 415, 422, 429), "medium",
                  "Validate the input in the schema; return a generic error.", bad=trace)


def test_traversal(c, probe):
    if not probe:
        skip("C2", "traversal", "no protected GET found")
        return
    rest = probe[len("/api/v1/"):]
    for p in (f"/api/v1/./{rest}", f"/api/v1/x/../{rest}", f"/api/v1/x/%2e%2e/{rest}",
              f"/api/v1/x%2f..%2f{rest}", f"/api/v1//{rest}", f"/api/v1/{rest}%2f"):
        r = c.send("C2", "GET", p)
        judge(f"C2 {p}", "traversal", r, (401, 403, 404), "high",
              "Apply auth per route, not by path-prefix matching.")


def test_signing(c, tok_a):
    p, hdr = CFG["signed_get_path"], CFG["signature_header"]
    if not (SIGNER and p and hdr):
        skip("D1", "signing", "fill in SIGNER, signed_get_path, signature_header in the script")
        return

    def signed(ts=None):
        return SIGNER("GET", p, b"", tok_a, ts or int(time.time()), secrets.token_hex(16))
    first = signed()
    r = c.send("D1", "GET", p, token=tok_a, headers=first)
    if r.status != 200:  # without this, every rejection below would be a false PASS
        skip("D1", "signing", f"valid signed control got {r.status}; check SIGNER")
        return
    bad = signed()
    bad[hdr] = bad[hdr][:-1] + ("A" if bad[hdr][-1] != "A" else "B")
    for name, h in (("unsigned", {}), ("wrong-signature", bad),
                    ("old-timestamp", signed(int(time.time()) - 86400)), ("replay", first)):
        judge(f"D1 {name}", "signing", c.send("D1", "GET", p, token=tok_a, headers=h),
              (400, 401, 403, 409), "high", "backend/app/core/request_signing.py")


def test_browser(c, spec, probe, tok_a):
    evil = "https://evil.example.invalid"
    for name, path, tok in (("public", CFG["public_path"], None), ("authed", probe, tok_a),
                            ("401", probe, None)):
        if not path:
            continue
        r = c.send("F1", "GET", path, token=tok, headers={"Origin": evil})
        if r.status is None:
            skip(f"F1 {name}", "browser", r.error)
            continue
        acao = r.headers.get("access-control-allow-origin")
        creds = r.headers.get("access-control-allow-credentials", "").lower() == "true"
        if acao in (evil, "null") and creds:
            record(f"F1 cors {name}", "CORS", "FINDING", "none observed",
                   "foreign origin allowed with credentials", r, "high", "Restrict CORS origins.")
        else:
            record(f"F1 cors {name}", "CORS", "PASS", "CORS policy", "not credentialed-reflected")
        missing = []
        if r.headers.get("x-content-type-options", "").lower() != "nosniff":
            missing.append("nosniff")
        if "x-frame-options" not in r.headers and \
           "frame-ancestors" not in r.headers.get("content-security-policy", ""):
            missing.append("frame protection")
        if name != "public" and "no-store" not in r.headers.get("cache-control", ""):
            missing.append("Cache-Control: no-store")
        record(f"F2 headers {name}", "headers", "FINDING" if missing else "PASS",
               "security headers" if not missing else "partial/none",
               "missing: " + ", ".join(missing) if missing else "present",
               r if missing else None, "low" if missing else None, "Security header middleware.")
    d = c.send("F3", "GET", "/docs")
    record("F3", "docs", "INCONCLUSIVE" if d.status is None else "PASS", "informational",
           f"/openapi.json exposed; /docs status {d.status}. Fine in development.")


def test_webhooks(c, spec):
    if not CFG["webhook_tests"]:
        skip("G1", "webhooks", "off by default. Set webhook_tests=true to send wrong-signature "
             "POSTs to webhook routes on this disposable backend only")
        return
    hooks = [p for m, p, _ in operations(spec) if m == "POST" and "webhook" in p.lower()]
    if not hooks:
        skip("G1", "webhooks", "no webhook routes in OpenAPI")
    body = {"event": "tf.security.noop", "type": "tf.security.noop", "data": {}}
    for p in hooks:
        for name, h in (("missing", {}), ("wrong", {"x-paystack-signature": "0" * 128,
                        "stripe-signature": "t=1,v1=" + "0" * 64, "x-opay-signature": "0" * 128})):
            judge(f"G1 {p} {name}", "webhooks", c.send("G1", "POST", fill(p), body, headers=h),
                  (400, 401, 403), "high", "Verify the provider HMAC before processing.")
    skip("G2", "payment status", "needs a pending test payment; confirm it is unchanged by hand")


def test_misc(c):
    junk = f"throwaway-{secrets.token_hex(8)}@example.invalid"
    _, r = login(c, junk, secrets.token_urlsafe(16), test="H1")
    judge("H1", "wrong password (unknown user)", r, (400, 401, 403, 423, 429), "critical",
          "Reject unknown credentials.")
    skip("H2", "account lockout", "threshold not tested (would need repeated wrong passwords)")
    port = CFG["ai_port"]
    if not port:
        skip("H3", "AI isolation", "set ai_port in config.json (see docker-compose)")
        return
    try:
        socket.create_connection((c.ip, int(port)), timeout=3).close()
        record("H3", "AI isolation", "FINDING", "none observed", f"port {port} accepts connections",
               None, "high", "Remove the AI service's published port in docker-compose.")
    except ConnectionRefusedError:
        record("H3", "AI isolation", "PASS", "not published on host", "connection refused")
    except OSError as e:
        skip("H3", "AI isolation", type(e).__name__)


def test_rate(c):  # last: wait for the window to empty, then burst on purpose
    time.sleep(PACE_WINDOW + 1)
    c.recent.clear()
    seen = []
    for _ in range(120):
        r = c.send("E1", "GET", CFG["public_path"], paced=False)
        seen.append(r.status)
        if r.status in (429, None):
            break
    if seen[-1] == 429:
        record("E1", "rate limit", "PASS", "rate limit", f"429 after {len(seen)} requests")
    elif all(s == 200 for s in seen):
        record("E1", "rate limit", "FINDING", "none observed",
               "no 429 in 120 requests (the limit may simply be higher)", r, "low",
               "Review the limiter settings for public routes.")
    else:
        skip("E1", "rate limit", f"statuses seen: {sorted(set(map(str, seen)))}")


def inventory():
    """Static hints about mechanisms in the code. Names only; not verified."""
    out = []
    app = ROOT / "backend" / "app"
    for f in sorted([*app.glob("core/*.py"), *app.glob("modules/*/router.py")]):
        src = f.read_text(errors="replace")
        names = set(re.findall(r"(?:Depends|Security)\(\s*([\w.]+)", src))
        names |= set(re.findall(r"@([\w.]*limit[\w.]*)", src, re.I))
        if f.parent.name == "core":
            names |= set(re.findall(r"^(?:async )?(?:def|class) ([A-Za-z]\w*)", src, re.M))
        if names:
            out.append(f"- `{f.relative_to(ROOT)}`: {', '.join(sorted(names))}")
    return out or ["- backend source not found"]


def report(spec):
    cell = lambda s: str(s).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    lines = ["# TradeFair security check",
             "Limited automated check. It cannot prove the app is secure.",
             f"Run settings: maze_enabled={MAZE_ON}, webhook_tests={CFG['webhook_tests']}, "
             f"pacing={PACE_MAX} requests per {int(PACE_WINDOW)} s.", "",
             "| Test | Area | Result | Protection | Note |", "|---|---|---|---|---|"]
    lines += ["| " + " | ".join(cell(x[k]) for k in ("id", "area", "result", "prot", "note")) + " |"
              for x in RESULTS]
    found = [x for x in RESULTS if x["result"] == "FINDING"]
    lines += ["", "## Findings"]
    if not found:
        lines.append("No confirmed findings. Passed tests and their protection are in the table.")
    for x in found:
        lines += [f"### [{x['sev']}] {x['id']}", x["note"], f"Likely fix: {x['fix']}"]
        r = x["r"]
        if r:
            hdrs = {k: v for k, v in r.sent.items()
                    if not re.search("authorization|cookie|signature|nonce", k, re.I)}
            lines += ["```", f"{r.method} {r.path}", redact(json.dumps(hdrs)),
                      f"status: {r.status}", redact(r.text[:300]).replace("```", ""), "```"]
    lines += ["", "## Operations with no security declared in OpenAPI (review each)"]
    lines += [f"- {m} {p}" for m, p, s in operations(spec) if not s]
    lines += ["", "## Mechanisms found in source (static hints)", *inventory()]
    (HERE / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for x in RESULTS:
        print(f"{x['result']:<13}{x['id']} | {x['area']} | {x['prot']} | {x['note']}")
    print(f"\n{len(found)} finding(s)." if found else "\nNo confirmed findings.")
    print(f"Full report: {HERE / 'report.md'}")
    return 1 if found else 0


def main():
    if os.environ.get("TF_DISPOSABLE_DB") != "yes":
        refuse("set TF_DISPOSABLE_DB=yes. Only run this against a throwaway database, "
               "never one with real data.")
    c = Client(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000")
    r = c.send("gate", "GET", "/openapi.json", timeout=10)
    spec = r.json()
    if r.status == 429:
        refuse("the target is rate limiting this checker. Wait about 60 seconds and retry.")
    if r.status != 200 or not isinstance(spec, dict) \
       or spec.get("info", {}).get("title") != "TradeFair API":
        refuse("/openapi.json is missing or info.title is not 'TradeFair API'")
    c.templates = list(spec.get("paths", {}))
    try:
        creds = {u: (os.environ[f"TF_TEST_{u}_EMAIL"], os.environ[f"TF_TEST_{u}_PASSWORD"])
                 for u in "AB"}
    except KeyError as e:
        print("Missing environment variable", e)
        return 3
    if creds["A"][0].lower() == creds["B"][0].lower():
        print("A and B must be different accounts")
        return 3
    SECRETS.extend(p for _, p in creds.values())
    toks = {}
    for u in "AB":  # exactly one attempt each, to avoid lockout
        toks[u], lr = login(c, *creds[u])
        if not toks[u]:
            print(f"Sign-in failed for {u} ({lr.status or lr.error}). Check password/config; "
                  "do not rerun repeatedly, the account can lock.")
            return 3
    probe = next((p for m, p, s in operations(spec) if m == "GET" and s and "{" not in p
                  and p.startswith("/api/v1/")
                  and c.send("probe", "GET", p, token=toks["A"]).status == 200), None)
    test_auth(c, spec, probe, toks["A"], creds["A"])
    test_authz(c, spec, toks["A"], toks["B"])
    test_input(c, toks["A"])
    test_traversal(c, probe)
    test_signing(c, toks["A"])
    test_browser(c, spec, probe, toks["A"])
    test_webhooks(c, spec)
    test_misc(c)
    test_rate(c)
    return report(spec)


if __name__ == "__main__":
    sys.exit(main())
