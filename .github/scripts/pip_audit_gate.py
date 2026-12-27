#!/usr/bin/env python3
"""pip-audit severity gate: fail CI only on HIGH/CRITICAL vulnerabilities.

pip-audit itself has no severity threshold, so this wrapper runs it in JSON
mode, resolves each vulnerability's severity through OSV (GHSA records carry
``database_specific.severity``; otherwise the record's CVSS v3 vector is
scored), and exits 1 iff any vulnerability is HIGH or CRITICAL (CVSS >= 7).
Unrated findings are listed but do not fail the gate (v1 behaviour).

Usage: pip_audit_gate.py [--disable-pip]
Exit codes: 0 = no high/critical, 1 = high/critical found, 2 = audit error.
Standard library only — runs inside whatever venv CI installed the deps into.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

OSV_BATCH_URL = "https://api.osv.dev/v1/querybatch"


def cvss3_base_score(vector: str) -> float | None:
    """CVSS v3.1 base score for a vector like ``CVSS:3.1/AV:N/AC:L/...``."""
    try:
        parts = dict(seg.split(":", 1) for seg in vector.split("/")[1:])
        av = {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2}[parts["AV"]]
        ac = {"L": 0.77, "H": 0.44}[parts["AC"]]
        ui = {"N": 0.85, "R": 0.62}[parts["UI"]]
        c = {"H": 0.56, "L": 0.22, "N": 0.0}[parts["C"]]
        i = {"H": 0.56, "L": 0.22, "N": 0.0}[parts["I"]]
        a = {"H": 0.56, "L": 0.22, "N": 0.0}[parts["A"]]
        scope_changed = parts.get("S") == "C"
        pr = (
            {"N": 0.85, "L": 0.68, "H": 0.50}
            if scope_changed
            else {"N": 0.85, "L": 0.62, "H": 0.27}
        )[parts["PR"]]
        iss = 1 - (1 - c) * (1 - i) * (1 - a)
        impact = (
            7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15
            if scope_changed
            else 6.42 * iss
        )
        exploitability = 8.22 * av * ac * pr * ui
        if impact <= 0:
            return 0.0
        raw = impact + exploitability
        if scope_changed:
            raw = min(1.08 * raw, 10.0)
        else:
            raw = min(raw, 10.0)
        # CVSS roundup: smallest 1-decimal value >= raw (float guard).
        return math.ceil((raw - 1e-9) * 10) / 10
    except (KeyError, ValueError, IndexError):
        return None


def severity_bucket(score: float) -> str:
    if score >= 9.0:
        return "CRITICAL"
    if score >= 7.0:
        return "HIGH"
    if score >= 4.0:
        return "MEDIUM"
    return "LOW"


def severity_of(osv_vuln: dict) -> str | None:
    """Severity bucket for one OSV record, or None when the record is unrated."""
    database_specific = osv_vuln.get("database_specific") or {}
    severity = str(database_specific.get("severity") or "").upper()
    if severity in ("CRITICAL", "HIGH", "LOW"):
        return severity
    if severity == "MODERATE":
        return "MEDIUM"
    for entry in osv_vuln.get("severity") or []:
        if str(entry.get("type", "")).startswith("CVSS_V3"):
            score = cvss3_base_score(str(entry.get("score", "")))
            if score is not None:
                return severity_bucket(score)
    return None


def osv_batch(ids: list[str]) -> dict[str, dict]:
    """Map every id OSV knows to its record (batch query, chunks of 100)."""
    found: dict[str, dict] = {}
    for start in range(0, len(ids), 100):
        chunk = ids[start : start + 100]
        payload = json.dumps({"queries": [{"id": vid} for vid in chunk]}).encode()
        request = urllib.request.Request(
            OSV_BATCH_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            results = json.load(response).get("results", [])
        for vid, result in zip(chunk, results):
            vulns = (result or {}).get("vulns") or []
            if vulns:
                found[vid] = vulns[0]
    return found


def evaluate(deps: list[dict], fetch=osv_batch) -> tuple[list[str], list[str]]:
    """(failing, unrated) report lines for pip-audit JSON ``dependencies``."""
    ids: set[str] = set()
    for dep in deps:
        for vuln in dep.get("vulns", []):
            ids.add(vuln["id"])
            ids.update(vuln.get("aliases", []) or [])
    records = fetch(sorted(ids)) if ids else {}

    failing: list[str] = []
    unrated: list[str] = []
    for dep in deps:
        for vuln in dep.get("vulns", []):
            bucket = None
            for candidate in [vuln["id"], *(vuln.get("aliases", []) or [])]:
                record = records.get(candidate)
                if record is not None:
                    bucket = severity_of(record)
                    if bucket is not None:
                        break
            label = f"{dep['name']}=={dep['version']} {vuln['id']}"
            if bucket in ("HIGH", "CRITICAL"):
                failing.append(f"{label} [{bucket}]")
            elif bucket is None:
                unrated.append(label)
    return failing, unrated


def _pip_audit_binary() -> str:
    sibling = Path(sys.executable).with_name("pip-audit")
    return str(sibling) if sibling.exists() else "pip-audit"


def main(argv: list[str]) -> int:
    # --disable-pip is only valid with pip-audit -r mode; this gate audits
    # the installed environment, so the flag (still passed by CI) is accepted
    # and ignored. Forwarding it made pip-audit exit 2 (found locally).
    proc = subprocess.run(
        [_pip_audit_binary(), "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        deps = json.loads(proc.stdout).get("dependencies", [])
    except json.JSONDecodeError:
        print(proc.stdout[-2000:])
        print(proc.stderr[-2000:], file=sys.stderr)
        return 2

    try:
        failing, unrated = evaluate(deps)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"gate error: OSV severity lookup failed ({exc}); cannot grade findings", file=sys.stderr)
        return 2
    total_vulns = sum(len(dep.get("vulns", [])) for dep in deps)
    vulnerable = sum(1 for dep in deps if dep.get("vulns"))
    print(f"pip-audit: {total_vulns} known vulnerabilities in {vulnerable} packages")
    for line in failing:
        print(f"  FAIL {line}")
    for line in unrated:
        print(f"  UNRATED (not gating): {line}")
    if failing:
        print(f"Gate FAILED: {len(failing)} high/critical vulnerabilities")
        return 1
    print("Gate passed: no high/critical vulnerabilities")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
