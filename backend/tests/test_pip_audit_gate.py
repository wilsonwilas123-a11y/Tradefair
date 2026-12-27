"""Unit tests for the CI pip-audit severity gate (.github/scripts/).

The gate itself shells out to pip-audit + the OSV API in CI; here the pure
decision logic is pinned (CVSS v3.1 scoring against known vectors, OSV
severity extraction, and the high/critical-only evaluation) with the OSV
fetch injected, so the suite stays offline.
"""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "pip_audit_gate",
    Path(__file__).resolve().parents[2] / ".github" / "scripts" / "pip_audit_gate.py",
)
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)


def test_cvss3_known_vectors() -> None:
    # Classic reference vectors.
    assert gate.cvss3_base_score("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H") == 9.8
    assert gate.cvss3_base_score("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N") == 7.5
    assert gate.cvss3_base_score("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:L") == 5.3
    assert gate.cvss3_base_score("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N") == 0.0
    # Scope-changed critical (e.g. the textbook S:C example scores 10.0/9.6+).
    changed = gate.cvss3_base_score("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H")
    assert changed is not None and changed >= 9.0
    assert gate.cvss3_base_score("CVSS:3.1/AV:N") is None
    assert gate.cvss3_base_score("not-a-vector") is None


def test_severity_bucket_thresholds() -> None:
    assert gate.severity_bucket(9.8) == "CRITICAL"
    assert gate.severity_bucket(9.0) == "CRITICAL"
    assert gate.severity_bucket(8.9) == "HIGH"
    assert gate.severity_bucket(7.0) == "HIGH"
    assert gate.severity_bucket(6.9) == "MEDIUM"
    assert gate.severity_bucket(4.0) == "MEDIUM"
    assert gate.severity_bucket(3.9) == "LOW"


def test_severity_of_ghsa_and_cvss_records() -> None:
    ghsa = {"database_specific": {"severity": "CRITICAL"}}
    assert gate.severity_of(ghsa) == "CRITICAL"
    moderate = {"database_specific": {"severity": "MODERATE"}}
    assert gate.severity_of(moderate) == "MEDIUM"
    cvss = {"severity": [{"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"}]}
    assert gate.severity_of(cvss) == "CRITICAL"
    assert gate.severity_of({"id": "PYSEC-0000-1"}) is None


def _fake_fetch(records):
    return lambda ids: {i: records[i] for i in ids if i in records}


def test_evaluate_gates_only_high_and_critical() -> None:
    deps = [
        {"name": "badlib", "version": "1.0", "vulns": [
            {"id": "PYSEC-2026-1", "aliases": ["GHSA-aaaa-bbbb-cccc"]}]},
        {"name": "midlib", "version": "2.0", "vulns": [
            {"id": "PYSEC-2026-2", "aliases": []}]},
        {"name": "shruglib", "version": "3.0", "vulns": [
            {"id": "PYSEC-2026-3", "aliases": []}]},
        {"name": "cleanlib", "version": "4.0", "vulns": []},
    ]
    records = {
        "GHSA-aaaa-bbbb-cccc": {"database_specific": {"severity": "HIGH"}},
        "PYSEC-2026-2": {"severity": [
            {"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:L"}]},
        # PYSEC-2026-3 deliberately unrated everywhere.
    }
    failing, unrated = gate.evaluate(deps, fetch=_fake_fetch(records))
    assert failing == ["badlib==1.0 PYSEC-2026-1 [HIGH]"]
    assert unrated == ["shruglib==3.0 PYSEC-2026-3"]


def test_evaluate_clean_tree() -> None:
    failing, unrated = gate.evaluate(
        [{"name": "cleanlib", "version": "4.0", "vulns": []}], fetch=_fake_fetch({})
    )
    assert failing == []
    assert unrated == []
