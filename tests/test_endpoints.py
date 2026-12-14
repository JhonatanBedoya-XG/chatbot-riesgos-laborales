"""Tests of the four API endpoints, through HTTP requests to the app."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlmodel import Session

from app.config_loader import settings
from app.database import is_database_connected
from app.exceptions import ChatbotServiceError


# ---------- /health ----------


def test_health_reports_ok_when_database_is_reachable(client: TestClient) -> None:
    """The health check answers 200 and 'connected' when the database works."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}


def test_health_reports_503_when_database_is_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The health check answers 503 and 'disconnected' when the database fails."""
    monkeypatch.setattr("app.routes.is_database_connected", lambda: False)

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "disconnected"}


def test_database_check_returns_false_when_connection_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A database error is caught and reported as False instead of crashing."""

    def failing_connect() -> None:
        """Simulate a database that cannot be reached."""
        raise OperationalError("SELECT 1", {}, Exception("database is down"))

    monkeypatch.setattr("app.database.engine", SimpleNamespace(connect=failing_connect))

    assert is_database_connected() is False


# ---------- /init_user ----------


def test_init_user_creates_user_with_default_role(client: TestClient) -> None:
    """A new user without a role gets the default role from config.yaml."""
    response = client.post("/init_user", json={"username": "ana"})

    assert response.status_code == 201
    assert response.json()["username"] == "ana"
    assert response.json()["role"] == "risk_expert"


def test_init_user_rejects_duplicate_username(client: TestClient) -> None:
    """Creating the same user twice returns 409 Conflict."""
    client.post("/init_user", json={"username": "ana"})

    response = client.post("/init_user", json={"username": "ana"})

    assert response.status_code == 409


def test_init_user_returns_409_when_duplicate_slips_past_the_check(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A duplicate that passes the pre-check (race) is still rejected with 409.

    find_user is forced to say "not found", as happens when two requests
    arrive at the same time; the database unique constraint must catch it.
    """
    client.post("/init_user", json={"username": "ana"})
    monkeypatch.setattr("app.services.find_user", lambda session, username: None)

    response = client.post("/init_user", json={"username": "ana"})

    assert response.status_code == 409


def test_init_user_rejects_unknown_role(client: TestClient) -> None:
    """A role that is not in config.yaml returns 400 Bad Request."""
    response = client.post("/init_user", json={"username": "ana", "role": "chef"})

    assert response.status_code == 400
    assert "chef" in response.json()["detail"]


def test_init_user_rejects_invalid_username(client: TestClient) -> None:
    """A username with spaces fails validation and returns 422."""
    response = client.post("/init_user", json={"username": "ana maria"})

    assert response.status_code == 422


def test_init_user_rejects_username_longer_than_50(client: TestClient) -> None:
    """50 characters is the limit; one more returns 422."""
    assert client.post("/init_user", json={"username": "a" * 50}).status_code == 201
    assert client.post("/init_user", json={"username": "b" * 51}).status_code == 422


@pytest.mark.usefixtures("fake_openai")
def test_surrounding_spaces_in_username_are_ignored(client: TestClient) -> None:
    """' ana ' is the same user as 'ana' in /init_user and /ask."""
    response = client.post("/init_user", json={"username": " ana "})

    assert response.status_code == 201
    assert response.json()["username"] == "ana"
    assert client.post("/init_user", json={"username": "ana"}).status_code == 409

    ask_response = client.post("/ask", json={"username": " ana ", "message": "Hello"})

    assert ask_response.status_code == 200
    assert ask_response.json()["username"] == "ana"


def test_init_user_returns_500_and_rolls_back_when_database_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A database failure other than a duplicate returns 500 and rolls back."""
    rollback_calls: list[bool] = []
    real_rollback = Session.rollback

    def failing_commit(self: Session) -> None:
        """Simulate a database that accepts the insert but fails to commit it."""
        self.flush()
        raise OperationalError("COMMIT", {}, Exception("database is locked"))

    def recording_rollback(self: Session) -> None:
        """Remember that the service rolled back, then really roll back."""
        rollback_calls.append(True)
        real_rollback(self)

    monkeypatch.setattr(Session, "commit", failing_commit)
    monkeypatch.setattr(Session, "rollback", recording_rollback)
    response = client.post("/init_user", json={"username": "ana"})
    monkeypatch.undo()

    assert response.status_code == 500
    assert "guardar" in response.json()["detail"]
    assert rollback_calls == [True]
    assert client.get("/history/ana").status_code == 404


# ---------- /ask ----------


@pytest.mark.usefixtures("fake_openai")
def test_ask_returns_answer_and_saves_it_in_history(client: TestClient) -> None:
    """A question returns the chatbot answer and is stored in the history."""
    client.post("/init_user", json={"username": "ana"})

    response = client.post("/ask", json={"username": "ana", "message": "Is a helmet needed?"})

    assert response.status_code == 200
    assert response.json()["response"] == "Fake answer to: Is a helmet needed?"
    history = client.get("/history/ana").json()
    assert history["messages"] == [
        {"question": "Is a helmet needed?", "response": "Fake answer to: Is a helmet needed?"}
    ]


@pytest.mark.usefixtures("fake_openai")
def test_ask_returns_500_when_user_role_was_removed_from_config(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If config.yaml no longer has the user's role, /ask answers 500."""
    client.post("/init_user", json={"username": "ana"})
    monkeypatch.delitem(settings["chatbot"]["roles"], "risk_expert")

    response = client.post("/ask", json={"username": "ana", "message": "Hello"})

    assert response.status_code == 500
    assert "risk_expert" in response.json()["detail"]


@pytest.mark.usefixtures("fake_openai")
def test_ask_rejects_unknown_user(client: TestClient) -> None:
    """Asking with a user that was never created returns 404."""
    response = client.post("/ask", json={"username": "nobody", "message": "Hello"})

    assert response.status_code == 404


@pytest.mark.usefixtures("fake_openai")
def test_ask_rejects_whitespace_only_question(client: TestClient) -> None:
    """A question made only of spaces returns 422 and is never saved."""
    client.post("/init_user", json={"username": "ana"})

    response = client.post("/ask", json={"username": "ana", "message": "    "})

    assert response.status_code == 422
    assert client.get("/history/ana").json()["messages"] == []


def test_ask_sends_the_system_prompt_of_the_user_role(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The chatbot receives the prompt of the user's role and the question."""
    received: dict[str, str] = {}

    def recording_answer(system_prompt: str, question: str) -> str:
        """Remember what the service sent to the chatbot."""
        received["system_prompt"] = system_prompt
        received["question"] = question
        return "Recorded"

    monkeypatch.setattr("app.services.get_chatbot_answer", recording_answer)
    client.post("/init_user", json={"username": "ana", "role": "risk_expert"})

    client.post("/ask", json={"username": "ana", "message": "Is a harness needed?"})

    assert received["system_prompt"] == settings["chatbot"]["roles"]["risk_expert"]
    assert received["question"] == "Is a harness needed?"


@pytest.mark.usefixtures("fake_openai")
def test_ask_rejects_message_longer_than_2000(client: TestClient) -> None:
    """2000 characters is the limit; one more returns 422."""
    client.post("/init_user", json={"username": "ana"})

    ok = client.post("/ask", json={"username": "ana", "message": "a" * 2000})
    too_long = client.post("/ask", json={"username": "ana", "message": "a" * 2001})

    assert ok.status_code == 200
    assert too_long.status_code == 422


@pytest.mark.usefixtures("fake_openai")
def test_ask_returns_500_and_saves_nothing_when_database_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If saving fails after OpenAI answered, the API answers 500 and rolls back."""
    client.post("/init_user", json={"username": "ana"})
    rollback_calls: list[bool] = []
    real_rollback = Session.rollback

    def failing_commit(self: Session) -> None:
        """Simulate a database that accepts the insert but fails to commit it."""
        self.flush()
        raise OperationalError("COMMIT", {}, Exception("database is locked"))

    def recording_rollback(self: Session) -> None:
        """Remember that the service rolled back, then really roll back."""
        rollback_calls.append(True)
        real_rollback(self)

    monkeypatch.setattr(Session, "commit", failing_commit)
    monkeypatch.setattr(Session, "rollback", recording_rollback)
    response = client.post("/ask", json={"username": "ana", "message": "Hello"})
    monkeypatch.undo()

    assert response.status_code == 500
    assert "guardar" in response.json()["detail"]
    assert rollback_calls == [True]
    assert client.get("/history/ana").json()["messages"] == []


def test_ask_returns_500_when_model_provider_is_not_configured(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unknown provider is a server configuration error: 500, nothing saved."""
    client.post("/init_user", json={"username": "ana"})
    monkeypatch.setenv(settings["llm"]["provider_env_var"], "unknown")

    response = client.post("/ask", json={"username": "ana", "message": "Hello"})

    assert response.status_code == 500
    assert "no está configurado" in response.json()["detail"]
    assert client.get("/history/ana").json()["messages"] == []


def test_ask_returns_502_and_saves_nothing_when_openai_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If OpenAI fails, the API answers 502 and the history stays empty."""

    def failing_answer(system_prompt: str, question: str) -> str:
        """Simulate an OpenAI failure."""
        raise ChatbotServiceError("El servicio del chatbot no está disponible en este momento")

    monkeypatch.setattr("app.services.get_chatbot_answer", failing_answer)
    client.post("/init_user", json={"username": "ana"})

    response = client.post("/ask", json={"username": "ana", "message": "Hello"})

    assert response.status_code == 502
    assert client.get("/history/ana").json()["messages"] == []


# ---------- /history/{username} ----------


@pytest.mark.usefixtures("fake_openai")
def test_history_ignores_spaces_around_username(client: TestClient) -> None:
    """The history of ' ana ' is the history of 'ana', as in the other endpoints."""
    client.post("/init_user", json={"username": "ana"})

    response = client.get("/history/%20ana%20")

    assert response.status_code == 200
    assert response.json()["username"] == "ana"


def test_history_is_empty_for_new_user(client: TestClient) -> None:
    """A user who never asked anything has an empty history."""
    client.post("/init_user", json={"username": "ana"})

    response = client.get("/history/ana")

    assert response.status_code == 200
    assert response.json() == {"username": "ana", "messages": []}


@pytest.mark.usefixtures("fake_openai")
def test_history_lists_messages_oldest_first(client: TestClient) -> None:
    """The history keeps the order in which the questions were asked."""
    client.post("/init_user", json={"username": "ana"})
    client.post("/ask", json={"username": "ana", "message": "First"})
    client.post("/ask", json={"username": "ana", "message": "Second"})

    response = client.get("/history/ana")

    questions = [item["question"] for item in response.json()["messages"]]
    assert questions == ["First", "Second"]


def test_history_rejects_unknown_user(client: TestClient) -> None:
    """Requesting the history of a user that does not exist returns 404."""
    response = client.get("/history/nobody")

    assert response.status_code == 404
