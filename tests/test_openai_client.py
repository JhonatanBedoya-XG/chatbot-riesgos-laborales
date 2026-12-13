"""Tests of the OpenAI client error handling (no real request is sent)."""

import pytest
from openai import OpenAIError

from app.exceptions import ChatbotServiceError
from app.openai_client import get_chatbot_answer


def test_missing_api_key_raises_chatbot_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without OPENAI_API_KEY the client fails with a clear error."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(ChatbotServiceError, match="API key"):
        get_chatbot_answer("You are an expert.", "Hello")


def test_openai_failure_raises_chatbot_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """An error from the OpenAI library becomes a ChatbotServiceError."""

    class FailingCompletions:
        """Stands in for client.chat.completions and always fails."""

        def create(self, **kwargs: object) -> None:
            """Simulate a failed request to OpenAI."""
            raise OpenAIError("connection refused")

    class FailingChat:
        """Stands in for client.chat."""

        completions = FailingCompletions()

    class FailingClient:
        """Stands in for the OpenAI client."""

        chat = FailingChat()

        def __init__(self, **kwargs: object) -> None:
            """Accept and ignore the same arguments as the real client."""

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", FailingClient)

    with pytest.raises(ChatbotServiceError):
        get_chatbot_answer("You are an expert.", "Hello")
