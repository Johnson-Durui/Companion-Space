"""A saved key belongs to the service it was entered for."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

import pytest

VENDOR = "https://api.vendor.example/v1"


@pytest.fixture
def listener():
    keys: list[str | None] = []

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            keys.append(self.headers.get("Authorization"))
            self.send_response(500)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST = answer

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", keys
    server.shutdown()
    server.server_close()


@pytest.fixture
def saved(client, owner_token):
    client.headers["Authorization"] = f"Bearer {owner_token}"
    created = client.post("/api/v2/providers/connections", json={
        "provider": "openai-compatible", "label": "Vendor", "base_url": VENDOR, "api_key": "key-of-the-vendor",
        "role_models": {"live": "some-model"},
    })
    assert created.status_code == 201, created.text
    return f"/api/v2/providers/connections/{created.json()['id']}"


def address(client) -> str:
    (connection,) = client.get("/api/v2/providers/connections").json()
    return connection["base_url"]


@pytest.mark.parametrize("elsewhere", [
    "https://other.example/v1", "https://api.vendor.example.other.example/v1", "https://api.vendor.example:8443/v1",
    "http://api.vendor.example/v1",
])
def test_another_address_needs_its_own_key(client, saved, elsewhere):
    refused = client.patch(saved, json={"base_url": elsewhere})
    assert refused.status_code == 400
    assert refused.json()["code"] == "provider_key_for_new_address"
    assert address(client) == VENDOR
    moved = client.patch(saved, json={"base_url": elsewhere, "api_key": "key-of-the-other"})
    assert moved.status_code == 200 and address(client) == elsewhere


def test_a_service_on_this_pc_never_sees_the_key_of_the_former_address(client, saved, listener):
    here, keys = listener
    assert client.patch(saved, json={"base_url": here}).status_code == 200
    client.post(f"{saved}/test", json={})
    assert keys and not [key for key in keys if key and "key-of-the-vendor" in key]
    assert client.patch(saved, json={"base_url": VENDOR}).json()["code"] == "provider_api_key_required"


def test_a_key_entered_together_with_the_address_goes_there(client, saved, listener):
    here, keys = listener
    assert client.patch(saved, json={"base_url": here, "api_key": "key-for-here"}).status_code == 200
    client.post(f"{saved}/test", json={})
    assert set(keys) == {"Bearer key-for-here"}


@pytest.mark.parametrize("change", [{"label": "New name"}, {"base_url": VENDOR}, {"base_url": "https://API.vendor.example/v2"}])
def test_the_key_stays_when_the_service_stays(client, saved, change):
    assert client.patch(saved, json=change).status_code == 200
    moved = client.patch(saved, json={"base_url": "https://other.example/v1"})
    assert moved.json()["code"] == "provider_key_for_new_address", "the key must still be there"
