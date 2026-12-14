"""Tests of the language model client (no real request is sent)."""

from collections.abc import Callable
from types import SimpleNamespace
from typing import Optional

import httpx2
import pytest
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    OpenAIError,
    RateLimitError,
)

from app.config_loader import settings
from app.exceptions import ChatbotConfigError, ChatbotServiceError
from app.openai_client import get_chatbot_answer

PROVIDER_ENV_VAR: str = settings["llm"]["provider_env_var"]


@pytest.fixture(autouse=True)
def use_default_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every test start with the default provider.

    The developer's .env may select another provider; removing the variable
    keeps the tests independent of that local choice.

    Args:
        monkeypatch (pytest.MonkeyPatch): pytest helper that restores the
            variable when the test ends.
    """
    monkeypatch.delenv(PROVIDER_ENV_VAR, raising=False)


def build_fake_client(
    create: Callable[..., object], client_options: Optional[dict[str, object]] = None
) -> type:
    """Build a class that imitates the OpenAI client.

    The fake exposes ``client.chat.completions.create``, the only method the
    application uses, and runs the given function when it is called.

    Args:
        create (Callable[..., object]): Function to run instead of the real request.
        client_options (Optional[dict[str, object]]): If given, the arguments
            used to build the client are copied here so a test can check them.

    Returns:
        type: A class that can replace ``OpenAI`` in app.openai_client.
    """

    class FakeClient:
        """Stands in for the OpenAI client."""

        def __init__(self, **kwargs: object) -> None:
            """Accept the same arguments as the real client and record them."""
            if client_options is not None:
                client_options.update(kwargs)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

    return FakeClient


def test_missing_api_key_raises_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without OPENAI_API_KEY the client fails with a clear configuration error."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(ChatbotConfigError, match="API key"):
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

    with pytest.raises(ChatbotServiceError, match="vacía"):
        get_chatbot_answer("You are an expert.", "Hello")


@pytest.mark.parametrize("content", [None, "", "   "])
def test_blank_message_content_raises_chatbot_error(
    monkeypatch: pytest.MonkeyPatch, content: Optional[str]
) -> None:
    """A choice whose text is missing, empty or only spaces is an empty answer."""

    def blank_create(**kwargs: object) -> object:
        """Simulate a response whose message has no usable text."""
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", build_fake_client(blank_create))

    with pytest.raises(ChatbotServiceError, match="vacía"):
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


@pytest.mark.parametrize("provider", ["openai", "gemini"])
def test_request_uses_the_selected_provider_settings(
    monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    """The request uses the URL, key, model and options of the selected provider."""
    provider_settings = settings["llm"]["providers"][provider]
    client_options: dict[str, object] = {}
    request: dict[str, object] = {}

    def recording_create(**kwargs: object) -> object:
        """Remember the request and return a valid answer."""
        request.update(kwargs)
        message = SimpleNamespace(content="Wear a harness.")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    monkeypatch.setenv(PROVIDER_ENV_VAR, provider)
    monkeypatch.setenv(provider_settings["api_key_env_var"], "test-key")
    monkeypatch.setattr(
        "app.openai_client.OpenAI", build_fake_client(recording_create, client_options)
    )

    get_chatbot_answer("You are an expert.", "Hello")

    assert request["model"] == provider_settings["model"]
    assert request["messages"] == [
        {"role": "system", "content": "You are an expert."},
        {"role": "user", "content": "Hello"},
    ]
    assert client_options == {
        "api_key": "test-key",
        "base_url": provider_settings["base_url"],
        "timeout": settings["llm"]["timeout_seconds"],
        "max_retries": settings["llm"]["max_retries"],
    }


def test_default_provider_is_used_when_none_is_selected(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the environment variable, the default provider from config.yaml answers."""
    default = settings["llm"]["default_provider"]
    client_options: dict[str, object] = {}

    def answering_create(**kwargs: object) -> object:
        """Simulate a successful response."""
        message = SimpleNamespace(content="Wear a harness.")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    monkeypatch.setenv(settings["llm"]["providers"][default]["api_key_env_var"], "test-key")
    monkeypatch.setattr(
        "app.openai_client.OpenAI", build_fake_client(answering_create, client_options)
    )

    get_chatbot_answer("You are an expert.", "Hello")

    assert client_options["base_url"] == settings["llm"]["providers"][default]["base_url"]


def test_unknown_provider_raises_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Selecting a provider that config.yaml does not define fails with a clear error."""
    monkeypatch.setenv(PROVIDER_ENV_VAR, "unknown")

    with pytest.raises(ChatbotConfigError, match="no está configurado"):
        get_chatbot_answer("You are an expert.", "Hello")


FAKE_REQUEST = httpx2.Request("POST", "https://provider.test/chat/completions")


def status_error(error_class: type[APIStatusError], status: int) -> APIStatusError:
    """Build an HTTP error of the openai library with the given status code.

    Args:
        error_class (type[APIStatusError]): Error class to build.
        status (int): HTTP status code the provider answered.

    Returns:
        APIStatusError: The error, ready to be raised by a fake client.
    """
    response = httpx2.Response(status, request=FAKE_REQUEST)
    return error_class("provider error", response=response, body=None)


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_code"),
    [
        (APITimeoutError(request=FAKE_REQUEST), 504, "PROVIDER_TIMEOUT"),
        (APIConnectionError(request=FAKE_REQUEST), 502, "PROVIDER_CONNECTION_ERROR"),
        (status_error(AuthenticationError, 401), 502, "PROVIDER_AUTH_FAILED"),
        (status_error(RateLimitError, 429), 503, "PROVIDER_RATE_LIMITED"),
        (status_error(NotFoundError, 404), 502, "PROVIDER_MODEL_NOT_FOUND"),
        (status_error(APIStatusError, 503), 503, "PROVIDER_UNAVAILABLE"),
        (status_error(BadRequestError, 400), 502, "PROVIDER_ERROR"),
    ],
)
def test_each_provider_failure_gets_its_own_code_and_status(
    monkeypatch: pytest.MonkeyPatch,
    error: OpenAIError,
    expected_status: int,
    expected_code: str,
) -> None:
    """Every kind of provider failure is told apart, with useful details and no key."""

    def failing_create(**kwargs: object) -> object:
        """Fail with the error under test."""
        raise error

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", build_fake_client(failing_create))

    with pytest.raises(ChatbotServiceError) as raised:
        get_chatbot_answer("You are an expert.", "Hello")

    assert raised.value.status_code == expected_status
    assert raised.value.code == expected_code
    assert raised.value.details["provider"] == settings["llm"]["default_provider"]
    assert "test-key" not in str(raised.value.details)
