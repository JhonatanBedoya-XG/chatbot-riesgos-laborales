"""Manejadores de errores: convierten cualquier error en una respuesta JSON uniforme.

Todas las respuestas de error tienen la misma forma::

    {"error": {"code": "...", "message": "...", "details": {...}, "path": "/ask"}}

- ``code``: código estable, pensado para programas (por ejemplo ``USER_NOT_FOUND``).
- ``message``: explicación en español, pensada para personas.
- ``details``: datos para diagnosticar el error (campo inválido, proveedor, etc.).
- ``path``: ruta de la petición que falló.

Además, cada error queda registrado en el log con el método, la ruta y el
código, para poder rastrearlo desde la terminal del servidor.
"""

import logging
from collections.abc import Mapping
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.exceptions import AppError
from app.schemas import USERNAME_RULE

logger = logging.getLogger(__name__)

# Máximo de caracteres del valor recibido que se muestra en un error de
# validación, para no devolver textos enormes (por ejemplo un mensaje de 5000).
MAX_RECEIVED_LENGTH = 100

# Explicación de la regla de formato de cada campo que usa un patrón.
FIELD_FORMAT_RULES: dict[str, str] = {"username": USERNAME_RULE}


def build_error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: Optional[dict[str, Any]] = None,
    headers: Optional[Mapping[str, str]] = None,
) -> JSONResponse:
    """Construye la respuesta JSON de error y la registra en el log.

    Los errores 4xx (culpa de la petición) se registran como WARNING y los
    5xx (culpa del servidor o de un servicio externo) como ERROR.

    Args:
        request (Request): Petición que falló.
        status_code (int): Código HTTP de la respuesta.
        code (str): Código estable del error.
        message (str): Explicación del error en español.
        details (Optional[dict[str, Any]]): Datos para diagnosticar el error.
        headers (Optional[Mapping[str, str]]): Cabeceras HTTP extra de la respuesta.

    Returns:
        JSONResponse: Respuesta con el formato de error común.
    """
    error_details = details or {}
    log_level = logging.ERROR if status_code >= 500 else logging.WARNING
    logger.log(
        log_level,
        "%s %s -> %s %s: %s | detalles: %s",
        request.method,
        request.url.path,
        status_code,
        code,
        message,
        error_details,
    )
    body = {
        "error": {
            "code": code,
            "message": message,
            "details": error_details,
            "path": request.url.path,
        }
    }
    return JSONResponse(status_code=status_code, content=body, headers=headers)


def handle_app_error(request: Request, error: Exception) -> JSONResponse:
    """Responde a los errores propios de la aplicación (AppError y sus hijos).

    Args:
        request (Request): Petición que falló.
        error (Exception): Error lanzado; se espera un AppError.

    Returns:
        JSONResponse: Respuesta con el código HTTP y los datos del error.
    """
    if not isinstance(error, AppError):
        return handle_unexpected_error(request, error)
    return build_error_response(
        request, error.status_code, error.code, error.message, error.details
    )


def describe_validation_problem(problem: dict[str, Any]) -> str:
    """Traduce al español un problema de validación de Pydantic.

    Args:
        problem (dict[str, Any]): Un elemento de ``RequestValidationError.errors()``.

    Returns:
        str: Explicación del problema en español.
    """
    problem_type = problem.get("type", "")
    context = problem.get("ctx") or {}
    field = str(problem.get("loc", ("",))[-1])

    if problem_type == "missing":
        return "Es obligatorio."
    if problem_type == "string_type":
        return "Debe ser texto."
    if problem_type == "string_too_short":
        return (
            f"Debe tener al menos {context.get('min_length')} caracteres "
            "(los espacios del inicio y del final no cuentan)."
        )
    if problem_type == "string_too_long":
        return f"Debe tener como máximo {context.get('max_length')} caracteres."
    if problem_type == "string_pattern_mismatch":
        rule = FIELD_FORMAT_RULES.get(field, "")
        return f"Tiene un formato no permitido. {rule}".strip()
    if problem_type == "json_invalid":
        return "El cuerpo de la petición no es un JSON válido."
    if problem_type in ("model_attributes_type", "dict_type"):
        return "El cuerpo de la petición debe ser un objeto JSON."
    # Caso no previsto: se usa el mensaje original de Pydantic (en inglés).
    return str(problem.get("msg", "Valor no válido."))


def handle_validation_error(request: Request, error: Exception) -> JSONResponse:
    """Responde 422 cuando los datos enviados no cumplen el formato esperado.

    Cada problema se devuelve con el campo afectado, la explicación en español
    y el valor recibido (recortado si es muy largo).

    Args:
        request (Request): Petición que falló.
        error (Exception): Error de validación de FastAPI.

    Returns:
        JSONResponse: Respuesta 422 con la lista de problemas encontrados.
    """
    if not isinstance(error, RequestValidationError):
        return handle_unexpected_error(request, error)

    problems = []
    for problem in error.errors():
        # loc indica dónde está el problema, por ejemplo ("body", "username").
        location = [str(part) for part in problem.get("loc", ())]
        item: dict[str, Any] = {
            "field": ".".join(location[1:]) or ".".join(location),
            "problem": describe_validation_problem(problem),
        }
        received = problem.get("input")
        if isinstance(received, str):
            item["received"] = received[:MAX_RECEIVED_LENGTH]
        problems.append(item)

    return build_error_response(
        request,
        422,
        "VALIDATION_ERROR",
        "Los datos enviados no son válidos. Revisa la lista de problemas en 'details.errors'.",
        {"errors": problems},
    )


def handle_http_error(request: Request, error: Exception) -> JSONResponse:
    """Responde con el formato común a los errores HTTP de FastAPI.

    Los más habituales son 404 (la ruta no existe) y 405 (el método no está
    permitido en esa ruta).

    Args:
        request (Request): Petición que falló.
        error (Exception): Error HTTP de Starlette/FastAPI.

    Returns:
        JSONResponse: Respuesta con el mismo código HTTP y el formato común.
    """
    if not isinstance(error, StarletteHTTPException):
        return handle_unexpected_error(request, error)

    if error.status_code == 404:
        code = "ROUTE_NOT_FOUND"
        message = "La ruta solicitada no existe. Consulta /docs para ver los endpoints."
    elif error.status_code == 405:
        code = "METHOD_NOT_ALLOWED"
        message = f"El método {request.method} no está permitido en esta ruta."
    else:
        code = f"HTTP_{error.status_code}"
        message = str(error.detail)

    # Las cabeceras se conservan; por ejemplo, 405 indica en "Allow" los métodos válidos.
    return build_error_response(
        request, error.status_code, code, message, headers=error.headers
    )


def handle_unexpected_error(request: Request, error: Exception) -> JSONResponse:
    """Responde 500 ante un error no previsto, sin exponer detalles internos.

    La traza completa queda en el log del servidor; el cliente solo recibe el
    tipo de error para poder reportarlo.

    Args:
        request (Request): Petición que falló.
        error (Exception): Error no previsto.

    Returns:
        JSONResponse: Respuesta 500 con el formato común.
    """
    logger.error(
        "Error inesperado en %s %s",
        request.method,
        request.url.path,
        exc_info=(type(error), error, error.__traceback__),
    )
    return build_error_response(
        request,
        500,
        "INTERNAL_ERROR",
        "Ocurrió un error inesperado en el servidor. El detalle quedó en el log.",
        {"error_type": type(error).__name__},
    )


def register_error_handlers(app: FastAPI) -> None:
    """Registra en la aplicación todos los manejadores de errores.

    Args:
        app (FastAPI): Aplicación a la que se le añaden los manejadores.
    """
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
