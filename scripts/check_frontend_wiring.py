#!/usr/bin/env python3
"""Beta wiring audit: does every frontend API call land on a real backend
route, and is every screen reachable?

Compares the axios calls in frontend/src (services/api.ts plus any direct
client/fetch usage) against the backend's own OpenAPI table, and checks
screen components against the registrations in frontend/App.tsx. Exit 1
when a frontend call has no backend route.

Run with the backend venv (needs the app importable):
  cd backend && .venv/bin/python ../scripts/check_frontend_wiring.py
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

PARAM_RE = re.compile(r"\{[^}]+\}")
CALL_RE = re.compile(r"\.(?:get|post|put|patch|delete)\(\s*`([^`]+)`")
FETCH_RE = re.compile(r"fetch\(\s*`([^`]+)`")


def norm(path: str) -> str:
    path = path.split("?")[0].rstrip("/")
    path = re.sub(r"\$\{[^}]+\}", "{}", path)  # template params first...
    path = PARAM_RE.sub("{}", path)               # ...then backend {param} style
    return re.sub(r"/{2,}", "/", path) or "/"


def backend_paths() -> set[str]:
    from app.main import create_app

    paths = create_app().openapi()["paths"]
    out = set()
    for path in paths:
        if path.startswith("/api/v1"):
            path = path[len("/api/v1"):]
        out.add(norm(path))
    return out


def frontend_calls() -> dict[str, list[str]]:
    calls: dict[str, list[str]] = {}
    for file in (ROOT / "frontend" / "src").rglob("*.ts*"):
        text = file.read_text(errors="ignore")
        for match in CALL_RE.finditer(text):
            raw = match.group(1)
            if not raw.startswith("/"):
                continue  # storage keys / topics that share the .get(`...`) shape
            calls.setdefault(norm(raw), []).append(f"{file.relative_to(ROOT)} :: {raw}")
        for match in FETCH_RE.finditer(text):
            raw = match.group(1)
            if "${" not in raw and not raw.startswith("/"):
                continue
            calls.setdefault(norm(raw), []).append(f"{file.relative_to(ROOT)} :: fetch {raw}")
    return calls


def screen_audit() -> tuple[list[str], list[str]]:
    app_tsx = (ROOT / "frontend" / "App.tsx").read_text(errors="ignore")
    registered = set(re.findall(r'<Stack\.Screen[^>]*name="([^"]+)"', app_tsx))
    # Screens register three ways: component={X}, render-prop children
    # ({(props) => <X .../>}), and plain JSX usage. Import lines don't count.
    app_body = "\n".join(ln for ln in app_tsx.splitlines() if not ln.lstrip().startswith("import"))
    exported: dict[str, Path] = {}
    for file in (ROOT / "frontend" / "src" / "screens").rglob("*.tsx"):
        text = file.read_text(errors="ignore")
        for name in re.findall(r"export (?:const|function|default function) (\w*Screen\w*)", text):
            exported[name] = file
    src_bodies: dict[Path, str] = {}
    for file in (ROOT / "frontend" / "src").rglob("*.ts*"):
        src_bodies[file] = "\n".join(
            ln for ln in file.read_text(errors="ignore").splitlines() if not ln.lstrip().startswith("import"))
    orphans = []
    for name, file in sorted(exported.items()):
        if name in app_body:
            continue
        if any(name in body for path, body in src_bodies.items() if path != file):
            continue
        orphans.append(name)
    return sorted(registered), orphans


def main() -> int:
    backend = backend_paths()
    calls = frontend_calls()

    def segments(path: str) -> list[str]:
        return [s for s in path.split("/") if s]

    def wildcard_match(front: str) -> bool:
        # Frontend builds action URLs dynamically (/orders/${id}/${action});
        # accept a backend route with the same shape and literal segments.
        fseg = segments(front)
        for cand in backend:
            cseg = segments(cand)
            if len(cseg) != len(fseg):
                continue
            if all(fs == "{}" or cs == "{}" or fs == cs for fs, cs in zip(fseg, cseg)):
                return True
        return False

    missing = {p: sites for p, sites in sorted(calls.items()) if p not in backend and not wildcard_match(p)}
    dynamic = [p for p in sorted(calls) if p not in backend and wildcard_match(p)]
    print(f"backend routes (api/v1 stripped): {len(backend)}")
    print(f"frontend HTTP calls found:          {len(calls)}")
    if missing:
        print(f"\nMISSING BACKEND ROUTES ({len(missing)}):")
        for path, sites in missing.items():
            print(f"  {path}")
            for site in sites[:3]:
                print(f"      {site}")
    else:
        print("\nAll frontend calls land on a real backend route.")
    if dynamic:
        print(f"Dynamic-action calls matched by shape ({len(dynamic)}):")
        for path in dynamic:
            print(f"  {path}")
    unused = backend - set(calls)
    print(f"backend routes with no frontend call yet: {len(unused)} (informational)")

    registered, orphans = screen_audit()
    print(f"\nStack.Screen registrations in App.tsx: {len(registered)}")
    if orphans:
        print(f"Screen components never referenced ({len(orphans)}):")
        for name in orphans:
            print(f"  {name}")
    else:
        print("Every exported screen component is referenced somewhere.")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
