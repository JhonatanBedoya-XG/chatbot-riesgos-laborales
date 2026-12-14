"""Cliente del modelo de lenguaje: el único módulo que habla con una API de IA externa.

Usa la librería oficial openai, que también funciona con cualquier proveedor
que ofrezca una API compatible con OpenAI (como Google Gemini) cambiando la
URL base. El proveedor se elige en config.yaml o con una variable de entorno.

Tener la llamada externa aislada aquí hace que el resto del código no dependa
de la librería openai, y que las pruebas puedan reemplazar esta única función
por una falsa.
"""

import logging
import os
import time
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    NotFoundError,
    OpenAI,
    OpenAIError,
    PermissionDeniedError,
    RateLimitError,
)

from app.config_loader import settings
from app.exceptions import ChatbotConfigError, ChatbotServiceError

logger = logging.getLogger(__name__)


def get_provider_settings() -> tuple[str, dict[str, Any]]:
    """Devuelve el nombre y la configuración del proveedor que debe responder.

    Manda la variable de entorno indicada en ``llm.provider_env_var``; si no
    está definida, se usa ``llm.default_provider`` de config.yaml.

    Returns:
        tuple[str, dict[str, Any]]: Nombre del proveedor y su configuración
        (base_url, api_key_env_var y model).

    Raises:
        ChatbotConfigError: Si el proveedor elegido no está definido en config.yaml.
    """
    llm_settings = settings["llm"]
    provider = os.getenv(llm_settings["provider_env_var"]) or llm_settings["default_provider"]
    provider_settings = llm_settings["providers"].get(provider)
    if provider_settings is None:
        raise ChatbotConfigError(
            f"El proveedor '{provider}' no está configurado",
            {"provider": provider, "available_providers": list(llm_settings["providers"])},
        )
    return provider, provider_settings


def describe_provider_error(error: OpenAIError) -> tuple[int, str, str]:
    """Traduce un error de la librería openai a un error claro para el cliente.

    El orden importa: APITimeoutError es un caso particular de
    APIConnectionError, así que se revisa primero.

    Args:
        error (OpenAIError): Error lanzado por la librería openai.

    Returns:
        tuple[int, str, str]: Código HTTP, código del error y mensaje en español.
    """
    if isinstance(error, APITimeoutError):
        return 504, "PROVIDER_TIMEOUT", "El proveedor del modelo tardó demasiado en responder."
    if isinstance(error, APIConnectionError):
        return (
            502,
            "PROVIDER_CONNECTION_ERROR",
            "No se pudo conectar con el proveedor del modelo. Revisa la conexión a internet.",
        )
    if isinstance(error, (AuthenticationError, PermissionDeniedError)):
        return (
            502,
            "PROVIDER_AUTH_FAILED",
            "El proveedor rechazó la API key configurada. Revisa la key en el archivo .env.",
        )
    if isinstance(error, RateLimitError):
        return (
            503,
            "PROVIDER_RATE_LIMITED",
            "Se superó el límite de peticiones o la cuota del proveedor. Intenta más tarde.",
        )
    if isinstance(error, NotFoundError):
        return (
            502,
            "PROVIDER_MODEL_NOT_FOUND",
            "El proveedor no encontró el modelo configurado. Revisa 'model' en config.yaml.",
        )
    if isinstance(error, APIStatusError) and error.status_code >= 500:
        return (
            503,
            "PROVIDER_UNAVAILABLE",
            "El proveedor del modelo está saturado o no disponible. Intenta más tarde.",
        )
    return 502, "PROVIDER_ERROR", "El proveedor del modelo devolvió un error inesperado."


def get_chatbot_answer(system_prompt: str, question: str) -> str:
    """Envía una pregunta al modelo configurado y devuelve su respuesta.

    El system prompt define el papel que cumple el modelo (por ejemplo,
    experto en evaluación de riesgos laborales); la pregunta es el mensaje del
    usuario.

    Args:
        system_prompt (str): Instrucciones que definen el rol del chatbot.
        question (str): Texto escrito por el usuario.

    Returns:
        str: La respuesta generada por el modelo.

    Raises:
        ChatbotConfigError: Si el proveedor o su API key no están configurados.
        ChatbotServiceError: Si el proveedor falla o devuelve una respuesta vacía.
    """
    provider, provider_settings = get_provider_settings()
    model = provider_settings["model"]
    key_variable = provider_settings["api_key_env_var"]
    api_key = os.getenv(key_variable)
    if not api_key:
        raise ChatbotConfigError(
            f"La API key de '{provider}' no está configurada (variable {key_variable})",
            {"provider": provider, "api_key_env_var": key_variable},
        )

    client = OpenAI(
        api_key=api_key,
        # None mantiene la URL oficial de OpenAI; otros proveedores fijan la suya.
        base_url=provider_settings["base_url"],
        timeout=settings["llm"]["timeout_seconds"],
        max_retries=settings["llm"]["max_retries"],
    )

    # Datos que acompañan a cualquier error del proveedor (nunca la key).
    error_details: dict[str, Any] = {"provider": provider, "model": model}
    started = time.perf_counter()
    try:
        completion = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": question},
            ],
        )
    except OpenAIError as error:
        elapsed = time.perf_counter() - started
        status_code, code, message = describe_provider_error(error)
        upstream_status = getattr(error, "status_code", None)
        # El mensaje original del proveedor va solo al log, no al cliente.
        logger.error(
            "Falló la petición a '%s' (modelo %s) tras %.1f s: %s %s | %s",
            provider,
            model,
            elapsed,
            type(error).__name__,
            upstream_status,
            error,
        )
        raise ChatbotServiceError(
            message,
            {**error_details, "upstream_status": upstream_status},
            code=code,
            status_code=status_code,
        ) from error

    elapsed = time.perf_counter() - started
    answer = completion.choices[0].message.content if completion.choices else None
    # Una respuesta hecha solo de espacios es tan inútil como no tener respuesta.
    if not answer or not answer.strip():
        logger.error("'%s' (modelo %s) devolvió una respuesta vacía", provider, model)
        raise ChatbotServiceError(
            "El chatbot devolvió una respuesta vacía", error_details, code="PROVIDER_EMPTY_ANSWER"
        )

    logger.info("'%s' (modelo %s) respondió en %.1f s", provider, model, elapsed)
    return answer
