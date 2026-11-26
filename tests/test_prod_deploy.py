"""The production image and stack (P22, ADR 0036): static checks on the Dockerfile,
docker-compose.prod.yml and deploy/Caddyfile, plus the double-proxy client address.

They read the files only; nothing is built or started. `make prod-up` is checked by hand
(see the P22 devlog entry), and CI builds the prod image.
"""

import re
from typing import Any

import yaml

from poneglyph.api.app import max_body_bytes
from poneglyph.api.client_ip import bucket_key, client_address, parse_networks
from poneglyph.config import Settings
from tests.conftest import REPO_ROOT

COMPOSE = REPO_ROOT / "docker-compose.prod.yml"
CADDYFILE = REPO_ROOT / "deploy/Caddyfile"
DOCKERFILE = REPO_ROOT / "Dockerfile"
LONG_RUNNING = ("caddy", "api", "db")
DOX_CADDY = "10.89.0.10"  # where Dox's Caddy joins `edge` (docs/runbook.md)
OUR_CADDY = "10.89.1.10"


def compose() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    return data


def caddyfile_without_comments() -> str:
    lines = CADDYFILE.read_text(encoding="utf-8").splitlines()
    return "\n".join(line.split("#", 1)[0] for line in lines)


def prod_stage() -> str:
    text = DOCKERFILE.read_text(encoding="utf-8")
    return text.split("AS prod", 1)[1]


def test_every_service_has_a_memory_limit() -> None:
    services = compose()["services"]
    for name, service in services.items():
        assert "mem_limit" in service, name
    limits = {name: services[name]["mem_limit"] for name in LONG_RUNNING}
    assert limits == {"caddy": "64m", "api": "256m", "db": "256m"}


def test_only_caddy_publishes_a_port_and_only_on_loopback() -> None:
    services = compose()["services"]
    assert "ports" not in services["api"] and "ports" not in services["db"]
    assert services["caddy"]["ports"] == ["127.0.0.1:8080:80"]


def test_trusted_proxies_are_exactly_the_two_caddys() -> None:
    services = compose()["services"]
    assert services["api"]["environment"]["TRUSTED_PROXIES"] == f"{DOX_CADDY},{OUR_CADDY}"
    caddy_networks = services["caddy"]["networks"]
    assert caddy_networks["internal"]["ipv4_address"] == OUR_CADDY
    assert "poneglyph-caddy" in caddy_networks["edge"]["aliases"]
    assert f"trusted_proxies static {DOX_CADDY}" in caddyfile_without_comments()


def test_caddy_has_no_access_log_and_caps_the_body() -> None:
    config = caddyfile_without_comments()
    # The only `log` block is the global default logger (error lines); no site access log.
    site = config.split(":80 {", 1)[1]
    assert not re.search(r"^\s*log\b", site, re.MULTILINE), "access logging must stay off"
    [size] = re.findall(r"max_size\s+(\d+)B", config)
    default_chars: int = Settings.model_fields["max_claim_chars"].default
    assert int(size) == max_body_bytes(default_chars) == 3024


def test_secrets_come_from_env_prod_not_the_image() -> None:
    services = compose()["services"]
    for name in ("api", "db", "migrate", "ingest"):
        assert services[name]["env_file"] == ".env.prod", name
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env.prod" in gitignore
    dockerignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in dockerignore and "data/raw" in dockerignore


def test_postgres_is_sized_for_a_small_box() -> None:
    command = compose()["services"]["db"]["command"]
    settings = dict(item.split("=", 1) for item in command if "=" in item)
    assert settings == {
        "shared_buffers": "64MB",
        "effective_cache_size": "128MB",
        "work_mem": "2MB",
        "maintenance_work_mem": "32MB",
        "max_connections": "30",
    }


def test_db_pool_fits_under_max_connections() -> None:
    from poneglyph.db.session import MAX_OVERFLOW, POOL_SIZE

    engines_in_the_api = 3  # the app's, plus one per budget guard (extraction, explanation)
    assert engines_in_the_api * (POOL_SIZE + MAX_OVERFLOW) <= 30 - 5  # room for one-offs


def test_migrations_and_ingest_are_one_offs() -> None:
    services = compose()["services"]
    for name in ("migrate", "ingest"):
        assert services[name]["profiles"] == ["tools"], name
        assert "restart" not in services[name], name
    assert services["migrate"]["command"] == ["alembic", "upgrade", "head"]
    assert services["ingest"]["volumes"] == ["./data/raw:/app/data/raw:ro"]


def test_prod_image_is_non_root_without_dev_tools_and_logs_no_clients() -> None:
    stage = prod_stage()
    assert "USER 10001:10001" in stage
    assert "/uv" not in stage and "uv sync" not in stage  # no uv in the final image
    [cmd] = [line for line in stage.splitlines() if line.startswith("CMD ")]
    assert "--no-access-log" in cmd and "--no-proxy-headers" in cmd
    deps = DOCKERFILE.read_text(encoding="utf-8").split("AS prod", 1)[0]
    assert "--no-dev" in deps


def test_client_behind_both_caddys_is_the_real_client() -> None:
    trusted = parse_networks([DOX_CADDY, OUR_CADDY])
    # Dox's Caddy appends the client; ours appends Dox's Caddy; the api's peer is ours.
    address = client_address(OUR_CADDY, f"203.0.113.7, {DOX_CADDY}", trusted)
    assert address == "203.0.113.7"
    # IPv6 client through both.
    v6 = client_address(OUR_CADDY, f"2001:db8:5:6::9, {DOX_CADDY}", trusted)
    assert bucket_key(v6) == "2001:db8:5:6::/64"
    # A client's own forged entry sits left of what the Caddys append, so it's ignored.
    forged = client_address(OUR_CADDY, f"1.1.1.1, 203.0.113.7, {DOX_CADDY}", trusted)
    assert forged == "203.0.113.7"
    # The docker gateway (where local published-port traffic appears from) isn't trusted.
    assert client_address(OUR_CADDY, "10.89.0.1", trusted) == "10.89.0.1"


def test_caddy_error_log_drops_client_addresses() -> None:
    """Caddy's error log records the whole request when the api is unreachable; the global
    default logger must delete the address fields (found on the live server in P23a)."""
    config = caddyfile_without_comments()
    global_block = config.split(":80 {", 1)[0]
    assert "log default" in global_block and "format filter" in global_block
    for field in (
        "request>remote_ip",
        "request>client_ip",
        "request>remote_port",
        "request>headers>X-Forwarded-For",
    ):
        assert re.search(rf"{re.escape(field)}\s+delete", global_block), field
