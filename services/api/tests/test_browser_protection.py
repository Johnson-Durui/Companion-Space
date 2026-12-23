"""What the app tells the browser, so that neither foreign pages nor study material can act in the learner's name."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def browser(isolated_settings):
    with TestClient(create_app(settings=isolated_settings), base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as client:
        yield client


@pytest.mark.parametrize("origin", ["http://localhost:3000", "http://127.0.0.1:5173", "http://localhost:5173"])
def test_a_page_of_another_program_on_this_pc_gets_no_session(browser, origin):
    answer = browser.post("/api/v2/session/bootstrap", headers={"Origin": origin})
    assert answer.status_code == 403
    assert "access-control-allow-origin" not in answer.headers


def test_developers_can_let_their_own_page_in(isolated_settings):
    settings = isolated_settings.model_copy(update={"allowed_origins": "http://localhost:3000"})
    with TestClient(create_app(settings=settings), base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as client:
        assert client.post("/api/v2/session/bootstrap", headers={"Origin": "http://localhost:3000"}).status_code == 200
