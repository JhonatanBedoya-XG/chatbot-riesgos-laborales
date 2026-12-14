"""Pruebas del cliente del modelo de lenguaje (no se envía ninguna petición real)."""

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
    """Hace que cada prueba empiece con el proveedor por defecto.

    El .env del desarrollador puede seleccionar otro proveedor; quitar la
    variable mantiene las pruebas independientes de esa elección local.

    Args:
        monkeypatch (pytest.MonkeyPatch): utilidad de pytest que restaura la
            variable cuando termina la prueba.
    """
    monkeypatch.delenv(PROVIDER_ENV_VAR, raising=False)


def build_fake_client(
    create: Callable[..., object], client_options: Optional[dict[str, object]] = None
) -> type:
    """Construye una clase que imita al cliente de OpenAI.

    El simulacro expone ``client.chat.completions.create``, el único método que
    usa la aplicación, y ejecuta la función indicada cuando se llama.

    Args:
        create (Callable[..., object]): Función que se ejecuta en lugar de la petición real.
        client_options (Optional[dict[str, object]]): Si se indica, los argumentos
            usados para construir el cliente se copian aquí para que una prueba pueda verificarlos.

    Returns:
        type: Una clase que puede reemplazar a ``OpenAI`` en app.openai_client.
    """

    class FakeClient:
        """Reemplaza al cliente de OpenAI."""

        def __init__(self, **kwargs: object) -> None:
            """Acepta los mismos argumentos que el cliente real y los registra."""
            if client_options is not None:
                client_options.update(kwargs)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

    return FakeClient


def test_missing_api_key_raises_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin OPENAI_API_KEY el cliente falla con un error de configuración claro."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(ChatbotConfigError, match="API key"):
        get_chatbot_answer("You are an expert.", "Hello")


def test_openai_failure_raises_chatbot_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un error de la biblioteca de OpenAI se convierte en un ChatbotServiceError."""

    def failing_create(**kwargs: object) -> object:
        """Simula una petición fallida a OpenAI."""
        raise OpenAIError("connection refused")

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", build_fake_client(failing_create))

    with pytest.raises(ChatbotServiceError):
        get_chatbot_answer("You are an expert.", "Hello")


def test_empty_openai_answer_raises_chatbot_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Una respuesta sin choices se convierte en un ChatbotServiceError, no en un fallo."""

    def empty_create(**kwargs: object) -> object:
        """Simula una respuesta que no contiene ninguna respuesta útil."""
        return SimpleNamespace(choices=[])

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", build_fake_client(empty_create))

    with pytest.raises(ChatbotServiceError, match="vacía"):
        get_chatbot_answer("You are an expert.", "Hello")


@pytest.mark.parametrize("content", [None, "", "   "])
def test_blank_message_content_raises_chatbot_error(
    monkeypatch: pytest.MonkeyPatch, content: Optional[str]
) -> None:
    """Un choice cuyo texto falta, está vacío o solo tiene espacios es una respuesta vacía."""

    def blank_create(**kwargs: object) -> object:
        """Simula una respuesta cuyo mensaje no tiene texto utilizable."""
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", build_fake_client(blank_create))

    with pytest.raises(ChatbotServiceError, match="vacía"):
        get_chatbot_answer("You are an expert.", "Hello")


def test_successful_answer_is_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    """El texto del primer choice se devuelve como respuesta."""

    def answering_create(**kwargs: object) -> object:
        """Simula una respuesta exitosa de OpenAI."""
        message = SimpleNamespace(content="Wear a harness.")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", build_fake_client(answering_create))

    assert get_chatbot_answer("You are an expert.", "Hello") == "Wear a harness."


@pytest.mark.parametrize("provider", ["openai", "gemini"])
def test_request_uses_the_selected_provider_settings(
    monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    """La petición usa la URL, la clave, el modelo y las opciones del proveedor seleccionado."""
    provider_settings = settings["llm"]["providers"][provider]
    client_options: dict[str, object] = {}
    request: dict[str, object] = {}

    def recording_create(**kwargs: object) -> object:
        """Recuerda la petición y devuelve una respuesta válida."""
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
    """Sin la variable de entorno, responde el proveedor por defecto de config.yaml."""
    default = settings["llm"]["default_provider"]
    client_options: dict[str, object] = {}

    def answering_create(**kwargs: object) -> object:
        """Simula una respuesta exitosa."""
        message = SimpleNamespace(content="Wear a harness.")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    monkeypatch.setenv(settings["llm"]["providers"][default]["api_key_env_var"], "test-key")
    monkeypatch.setattr(
        "app.openai_client.OpenAI", build_fake_client(answering_create, client_options)
    )

    get_chatbot_answer("You are an expert.", "Hello")

    assert client_options["base_url"] == settings["llm"]["providers"][default]["base_url"]


def test_unknown_provider_raises_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Seleccionar un proveedor que config.yaml no define falla con un error claro."""
    monkeypatch.setenv(PROVIDER_ENV_VAR, "unknown")

    with pytest.raises(ChatbotConfigError, match="no está configurado"):
        get_chatbot_answer("You are an expert.", "Hello")


FAKE_REQUEST = httpx2.Request("POST", "https://provider.test/chat/completions")


def status_error(error_class: type[APIStatusError], status: int) -> APIStatusError:
    """Construye un error HTTP de la biblioteca openai con el código de estado indicado.

    Args:
        error_class (type[APIStatusError]): Clase de error que se va a construir.
        status (int): Código de estado HTTP con el que respondió el proveedor.

    Returns:
        APIStatusError: El error, listo para que lo lance un cliente simulado.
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
    """Cada tipo de fallo del proveedor se distingue, con detalles útiles y sin la clave."""

    def failing_create(**kwargs: object) -> object:
        """Falla con el error bajo prueba."""
        raise error

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", build_fake_client(failing_create))

    with pytest.raises(ChatbotServiceError) as raised:
        get_chatbot_answer("You are an expert.", "Hello")

    assert raised.value.status_code == expected_status
    assert raised.value.code == expected_code
    assert raised.value.details["provider"] == settings["llm"]["default_provider"]
    assert "test-key" not in str(raised.value.details)
