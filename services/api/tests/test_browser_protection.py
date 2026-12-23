"""What the app tells the browser, so that neither foreign pages nor study material can act in the learner's name."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.errors import CodedValueError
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


SECRET = r"C:\Users\somebody\my essay.txt: I was sad today"


def test_an_unexpected_error_names_its_place_in_the_log_and_not_what_was_said(isolated_settings, capsys):
    application = create_app(settings=isolated_settings)

    @application.get("/api/v2/broken")
    def broken():
        raise ValueError(SECRET)

    application.router.routes.insert(0, application.router.routes.pop())
    with TestClient(application, base_url="http://127.0.0.1:8000") as client:
        answer = client.get("/api/v2/broken")
    assert answer.status_code == 400 and answer.json()["code"] == "invalid_request"
    assert "sad" not in answer.text and "somebody" not in answer.text
    log = capsys.readouterr().err
    (line,) = [line for line in log.splitlines() if "GET /api/v2/broken was refused" in line]
    assert "ValueError" in line and "test_browser_protection.py" in line
    assert "sad" not in log


def test_a_sentence_written_for_the_learner_still_arrives(isolated_settings):
    application = create_app(settings=isolated_settings)

    @application.get("/api/v2/refused")
    def refused():
        raise CodedValueError("material_type_unsupported", "This file type is not supported.")

    application.router.routes.insert(0, application.router.routes.pop())
    with TestClient(application, base_url="http://127.0.0.1:8000") as client:
        answer = client.get("/api/v2/refused").json()
    assert (answer["code"], answer["message"]) == ("material_type_unsupported", "This file type is not supported.")
