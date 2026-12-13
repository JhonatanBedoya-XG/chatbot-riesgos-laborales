"""Tests of the OpenAI client error handling (no real request is sent)."""

from collections.abc import Callable
from types import SimpleNamespace

import pytest
from openai import OpenAIError

from app.exceptions import ChatbotServiceError
from app.openai_client import get_chatbot_answer


def build_fake_client(create: Callable[..., object]) -> type:
    """Build a class that imitates the OpenAI client.

    The fake exposes ``client.chat.completions.create``, the only method the
    application uses, and runs the given function when it is called.

    Args:
        create (Callable[..., object]): Function to run instead of the real request.

    Returns:
        type: A class that can replace ``OpenAI`` in app.openai_client.
    """

    class FakeClient:
        """Stands in for the OpenAI client."""

        def __init__(self, **kwargs: object) -> None:
            """Accept the same arguments as the real client and ignore them."""
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

    return FakeClient


def test_missing_api_key_raises_chatbot_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without OPENAI_API_KEY the client fails with a clear error."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(ChatbotServiceError, match="API key"):
        get_chatbot_answer("You are an expert.", "Hello")


def test_openai_failure_raises_chatbot_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """An error from the OpenAI library becomes a ChatbotServiceError."""

    def failing_create(**kwargs: object) -> object:
        """Simulate a failed request to OpenAI."""
        raise OpenAIError("connection refused")

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", build_fake_client(failing_create))

    with pytest.raises(ChatbotServiceError):
        get_chatbot_answer("You are an expert.", "Hello")


def test_empty_openai_answer_raises_chatbot_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A response without choices becomes a ChatbotServiceError, not a crash."""

    def empty_create(**kwargs: object) -> object:
        """Simulate a response that contains no answer."""
        return SimpleNamespace(choices=[])

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", build_fake_client(empty_create))

    with pytest.raises(ChatbotServiceError, match="empty"):
        get_chatbot_answer("You are an expert.", "Hello")


def test_successful_answer_is_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    """The text of the first choice is returned as the answer."""

    def answering_create(**kwargs: object) -> object:
        """Simulate a successful response from OpenAI."""
        message = SimpleNamespace(content="Wear a harness.")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", build_fake_client(answering_create))

    assert get_chatbot_answer("You are an expert.", "Hello") == "Wear a harness."
