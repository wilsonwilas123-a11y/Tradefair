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


def _members(services: dict, network: str) -> list[str]:
    return sorted(name for name, svc in services.items() if network in (svc.get("networks") or {}))


def test_ai_service_is_on_the_internal_network_and_the_egress_network():
    ai_nets = set(_compose()["services"]["ai"]["networks"])
    assert ai_nets == {"ai", "ai-egress"}, ai_nets


def test_internal_network_is_internal_and_only_backend_and_ai_are_on_it():
    doc = _compose()
    assert doc["networks"]["ai"]["internal"] is True, "the backend-shared network must be internal: true"
    assert _members(doc["services"], "ai") == ["ai", "app"]


def test_egress_network_is_not_internal_and_only_the_ai_service_is_on_it():
    doc = _compose()
    assert doc["networks"]["ai-egress"].get("internal") is not True, "outbound model calls need a non-internal network"
    assert _members(doc["services"], "ai-egress") == ["ai"]


def test_ai_service_listens_only_on_its_internal_address():
    # Binding to 0.0.0.0 would also listen on the ai-egress address, which the host can reach.
    ai = _compose()["services"]["ai"]
    internal_ip = ai["networks"]["ai"]["ipv4_address"]
    assert ai["environment"]["AI_HOST"] == internal_ip
    assert internal_ip != "0.0.0.0"


def test_internal_network_has_a_fixed_subnet_that_holds_the_ai_address():
    import ipaddress

    doc = _compose()
    subnet = ipaddress.ip_network(doc["networks"]["ai"]["ipam"]["config"][0]["subnet"])
    address = ipaddress.ip_address(_compose()["services"]["ai"]["networks"]["ai"]["ipv4_address"])
    assert address in subnet


def test_ai_service_can_reach_a_host_model_server():
    extra = _compose()["services"]["ai"].get("extra_hosts") or []
    assert "host.docker.internal:host-gateway" in extra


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


def test_dockerfile_health_probe_follows_the_bind_address():
    # The service listens on AI_HOST (its internal address in compose), so a probe pinned to 127.0.0.1 would fail.
    text = DOCKERFILE.read_text()
    health = [ln for ln in text.splitlines() if "HEALTHCHECK" in ln or "CMD sh -c" in ln]
    assert any("AI_HOST" in ln for ln in health), health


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
