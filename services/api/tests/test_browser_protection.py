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


def policy(answer) -> dict[str, set[str]]:
    rules = answer.headers["content-security-policy"].split(";")
    return {name: set(values) for name, *values in (rule.split() for rule in rules)}


@pytest.mark.parametrize("path", ["/", "/api/v2/providers/presets", "/static/avatars/missing.webp", "/nothing.txt"])
def test_every_answer_is_protected(browser, path):
    answer = browser.get(path)
    rules = policy(answer)
    assert rules["frame-ancestors"] == {"'none'"}, "no other page may show the app inside itself"
    assert rules["object-src"] == {"'none'"}
    scripts = rules["script-src"]
    assert "'self'" in scripts and not scripts & {"'unsafe-inline'", "'unsafe-eval'", "*", "data:", "blob:", "https:", "http:"}
    assert answer.headers["x-content-type-options"] == "nosniff"
    assert answer.headers["referrer-policy"] == "same-origin"


def test_no_page_of_the_app_loads_a_script_of_another_host(browser):
    for path in ("/docs", "/redoc", "/"):
        assert "//cdn." not in browser.get(path).text
    assert browser.get("/openapi.json").json()["info"]["title"]


def test_the_class_can_reach_its_own_server_and_no_other(browser):
    allowed = policy(browser.get("/"))["connect-src"]
    assert allowed == {"'self'", "ws://127.0.0.1:8000", "wss://127.0.0.1:8000"}


def test_a_strange_host_name_cannot_write_rules(browser):
    answer = browser.get("/", headers={"Host": "a.example;script-src *"})
    assert "a.example" not in answer.headers["content-security-policy"]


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
