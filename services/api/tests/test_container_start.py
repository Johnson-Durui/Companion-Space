"""In a container the browser of this PC does not arrive from 127.0.0.1 but through the network's gateway."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.local_peers import local_peers
from app.main import create_app

GATEWAY = "172.18.0.1"
NEIGHBOUR = "172.18.0.5"
ROUTES = """Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT
eth0\t000012AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0
eth0\t00000000\t010012AC\t0003\t0\t0\t0\t00000000\t0\t0\t0
"""


def open_session(settings, *, peer: str, host: str = "127.0.0.1:8000", origin: str | None = None):
    with TestClient(create_app(settings=settings), base_url=f"http://{host}", client=(peer, 51000)) as browser:
        headers = {"Origin": origin or f"http://{host}"}
        return browser.post("/api/v2/session/bootstrap", headers=headers)


@pytest.fixture
def in_container(isolated_settings):
    return isolated_settings.model_copy(update={"local_peers": GATEWAY})


def test_the_browser_of_this_pc_gets_in_through_the_gateway(in_container):
    answer = open_session(in_container, peer=GATEWAY)
    assert (answer.status_code, answer.json()["state"]) == (200, "ready")


@pytest.mark.parametrize("request_from", [
    {"peer": NEIGHBOUR},
    {"peer": GATEWAY, "host": "192.168.1.20:8000"},
    {"peer": GATEWAY, "host": "attacker.example"},
    {"peer": GATEWAY, "origin": "http://attacker.example"},
])
def test_nobody_else_gets_in(in_container, request_from):
    assert open_session(in_container, **request_from).status_code == 403


def test_a_start_without_a_container_trusts_no_gateway(isolated_settings):
    assert open_session(isolated_settings, peer=GATEWAY).status_code == 403


def test_the_gateway_is_read_from_the_routes_of_the_container(tmp_path):
    routes = tmp_path / "route"
    routes.write_text(ROUTES, encoding="ascii")
    assert local_peers("gateway, 192.168.65.1", routes) == {GATEWAY, "192.168.65.1"}
    assert local_peers("gateway", tmp_path / "missing") == frozenset()
    assert local_peers("", routes) == frozenset()


def test_an_address_that_is_none_is_named_at_the_start():
    with pytest.raises(ValueError, match="everyone"):
        local_peers("everyone")
