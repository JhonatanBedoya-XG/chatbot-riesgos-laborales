"""Shared pytest fixtures: a test client with an isolated in-memory database.

pytest loads this file automatically and makes its fixtures available to
every test in the folder.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app import database
from app.database import get_session

# app.main runs init_db() when it is imported. Pointing the module engine to an
# in-memory database first keeps the tests from creating or opening the real
# database.db file. This must happen before app.main is imported.
database.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)

from app.main import app  # pylint: disable=wrong-import-position  # noqa: E402


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Create a test client whose endpoints use a fresh in-memory database.

    Each test gets an empty database, so tests never affect each other or
    the real database.db file.

    Yields:
        TestClient: Client to send HTTP requests to the app without a server.
    """
    # "sqlite://" is an in-memory database. StaticPool reuses one connection,
    # otherwise every new connection would see a different empty database.
    test_engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(test_engine)

    def get_test_session() -> Iterator[Session]:
        """Provide a session bound to the in-memory database."""
        with Session(test_engine) as session:
            yield session

    # Endpoints that depend on get_session receive the test session instead.
    app.dependency_overrides[get_session] = get_test_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def fake_openai(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the OpenAI call with a fake that answers instantly.

    services.py imported get_chatbot_answer into its own namespace, so the
    fake must be placed there, not in openai_client.

    Args:
        monkeypatch (pytest.MonkeyPatch): pytest helper that undoes the
            replacement when the test ends.
    """

    def fake_answer(system_prompt: str, question: str) -> str:
        """Return a predictable answer without calling OpenAI."""
        return f"Fake answer to: {question}"

    monkeypatch.setattr("app.services.get_chatbot_answer", fake_answer)
