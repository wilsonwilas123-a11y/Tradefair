"""Static guards on the AI service's network isolation.

These do not start Docker (it is not available in CI here). They pin the properties that make the
live check in deploy/verify_ai_isolation.sh meaningful, so a later edit cannot quietly publish the port.
The live check is the authority; this file keeps the compose and Dockerfile from drifting back.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy" / "docker-compose.prod.yml"
DOCKERFILE = ROOT / "ai_service" / "Dockerfile"


def _compose() -> dict:
    return yaml.safe_load(COMPOSE.read_text())


def test_ai_service_publishes_no_port():
    ai = _compose()["services"]["ai"]
    assert "ports" not in ai, "the AI service must not be published to the host"
    assert "expose" not in ai, "no expose either: nothing outside the private network may see it"


def test_ai_service_is_only_on_the_private_ai_network():
    doc = _compose()
    assert doc["services"]["ai"]["networks"] == ["ai"]
    assert doc["networks"]["ai"] == {"driver": "bridge"}


def test_only_the_backend_joins_the_ai_network():
    services = _compose()["services"]
    on_ai = sorted(name for name, svc in services.items() if "ai" in (svc.get("networks") or []))
    assert on_ai == ["ai", "app"], f"only the AI service and the backend may join the ai network, got {on_ai}"


def test_edge_proxy_cannot_reach_the_ai_service():
    nginx = _compose()["services"]["nginx"]
    assert "ai" not in (nginx.get("networks") or [])


def test_backend_addresses_the_ai_service_by_private_name():
    app_env = _compose()["services"]["app"]["environment"]
    assert app_env["AI_SERVICE_URL"] == "http://ai:8100"


def test_service_key_stays_required_in_compose():
    # Defence in depth: isolation is not the only control, so the key must still be wired and mandatory.
    ai_env = _compose()["services"]["ai"]["environment"]
    assert "AI_SERVICE_SHARED_SECRET" in ai_env and "must be set" in ai_env["AI_SERVICE_SHARED_SECRET"]
    app_env = _compose()["services"]["app"]["environment"]
    assert "AI_SERVICE_SHARED_SECRET" in app_env and "must be set" in app_env["AI_SERVICE_SHARED_SECRET"]


def test_dockerfile_does_not_expose_or_publish_the_port():
    text = DOCKERFILE.read_text()
    code_lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    assert not any(ln.lstrip().startswith("EXPOSE") for ln in code_lines), "no EXPOSE in the Dockerfile"
    assert "-p 127.0.0.1:8100" not in text, "the docs must not show a host port mapping"


def test_ai_service_config_file_is_required_not_optional():
    # The service refuses to start without its config. An optional env_file would let the stack come up with
    # no endpoints and fail later, so the file is required.
    env_file = _compose()["services"]["ai"]["env_file"]
    assert env_file == ["./ai.env"], env_file


def test_health_details_path_is_not_a_public_route_on_the_edge():
    # nginx must not forward the AI service's detail route. The AI service is not upstream of nginx at all,
    # but pin it so a later proxy block cannot expose /health/details without the key.
    nginx = (ROOT / "deploy" / "nginx.conf").read_text()
    assert "8100" not in nginx and "ai:" not in nginx
