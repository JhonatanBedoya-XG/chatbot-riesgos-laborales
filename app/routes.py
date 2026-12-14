"""Endpoints HTTP (controladores) de la API.

Cada función recibe la petición, llama a la lógica que necesita y devuelve la
respuesta. Aquí no hay lógica de negocio ni manejo de errores: los servicios
lanzan errores propios (app/exceptions.py) y app/error_handlers.py los
convierte en respuestas JSON con un formato común.
"""

from typing import Any

from fastapi import APIRouter, Depends, Response, status
from sqlmodel import Session

from app.database import get_session, is_database_connected
from app.schemas import (
    AskRequest,
    AskResponse,
    ErrorResponse,
    HealthResponse,
    HistoryItem,
    HistoryResponse,
    InitUserRequest,
    InitUserResponse,
)
from app.services import ask_chatbot, create_user, get_history

router = APIRouter()


def error_doc(description: str) -> dict[str, Any]:
    """Describe en Swagger una respuesta de error con el formato común.

    Args:
        description (str): Cuándo ocurre ese error.

    Returns:
        dict[str, Any]: Entrada para el parámetro ``responses`` de FastAPI.
    """
    return {"model": ErrorResponse, "description": description}


# Error de validación, común a los endpoints que reciben datos.
VALIDATION_ERROR_DOC = error_doc(
    "VALIDATION_ERROR: los datos no cumplen el formato; 'details.errors' indica cada campo"
)


@router.post(
    "/init_user",
    response_model=InitUserResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Usuarios"],
    summary="Crear un usuario",
    description=(
        "Crea un usuario y le asigna el rol del chatbot con el que va a conversar. "
        "Si no se envía un rol, se usa el rol por defecto de config.yaml."
    ),
    responses={
        400: error_doc("INVALID_ROLE: el rol no existe"),
        409: error_doc("USER_ALREADY_EXISTS: el nombre de usuario ya está en uso"),
        422: VALIDATION_ERROR_DOC,
        500: error_doc("STORAGE_ERROR: no se pudo guardar el usuario"),
    },
)
def init_user(
    request: InitUserRequest, session: Session = Depends(get_session)
) -> InitUserResponse:
    """Crea un usuario y le asigna el rol del chatbot.

    Si no se envía un rol, se usa el rol por defecto de config.yaml.

    Args:
        request (InitUserRequest): Nombre de usuario y rol opcional.
        session (Session): Sesión de base de datos que inyecta FastAPI.

    Returns:
        InitUserResponse: Confirmación con el usuario y el rol guardados.
    """
    user = create_user(session, request.username, request.role)
    return InitUserResponse(
        message="Usuario creado correctamente", username=user.username, role=user.role
    )


@router.post(
    "/ask",
    response_model=AskResponse,
    tags=["Chatbot"],
    summary="Hacer una pregunta al chatbot",
    description=(
        "Envía la pregunta al chatbot con el rol asignado al usuario y guarda "
        "la pregunta y la respuesta en su historial. Solo se guarda si el modelo responde."
    ),
    responses={
        404: error_doc("USER_NOT_FOUND: el usuario no existe"),
        422: VALIDATION_ERROR_DOC,
        500: error_doc(
            "ROLE_NOT_CONFIGURED, PROVIDER_NOT_CONFIGURED o STORAGE_ERROR: "
            "falta configuración en el servidor o no se pudo guardar"
        ),
        502: error_doc(
            "PROVIDER_AUTH_FAILED, PROVIDER_MODEL_NOT_FOUND, PROVIDER_CONNECTION_ERROR, "
            "PROVIDER_EMPTY_ANSWER o PROVIDER_ERROR: el proveedor del modelo falló"
        ),
        503: error_doc(
            "PROVIDER_RATE_LIMITED o PROVIDER_UNAVAILABLE: el proveedor está saturado "
            "o se agotó la cuota; intenta más tarde"
        ),
        504: error_doc("PROVIDER_TIMEOUT: el proveedor tardó demasiado en responder"),
    },
)
def ask(request: AskRequest, session: Session = Depends(get_session)) -> AskResponse:
    """Envía una pregunta al chatbot y devuelve su respuesta.

    El chatbot responde con el rol asignado al usuario, y la pregunta y la
    respuesta se guardan en su historial.

    Args:
        request (AskRequest): Nombre de usuario y pregunta.
        session (Session): Sesión de base de datos que inyecta FastAPI.

    Returns:
        AskResponse: La pregunta y la respuesta del chatbot.
    """
    message = ask_chatbot(session, request.username, request.message)
    return AskResponse(
        username=message.username, question=message.question, response=message.response
    )


@router.get(
    "/history/{username}",
    response_model=HistoryResponse,
    tags=["Chatbot"],
    summary="Consultar el historial de un usuario",
    description=(
        "Devuelve todas las preguntas y respuestas del usuario, "
        "de la más antigua a la más reciente."
    ),
    responses={404: error_doc("USER_NOT_FOUND: el usuario no existe")},
)
def history(username: str, session: Session = Depends(get_session)) -> HistoryResponse:
    """Devuelve las preguntas y respuestas de un usuario, de la más antigua a la más reciente.

    Se quitan los espacios del inicio y del final del nombre, la misma regla
    que aplican /init_user y /ask.

    Args:
        username (str): Nombre del usuario, tomado de la URL.
        session (Session): Sesión de base de datos que inyecta FastAPI.

    Returns:
        HistoryResponse: Los pares pregunta-respuesta del usuario.
    """
    username = username.strip()
    messages = get_history(session, username)
    items = [
        HistoryItem(question=message.question, response=message.response) for message in messages
    ]
    return HistoryResponse(username=username, messages=items)


@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["Salud"],
    summary="Estado del servicio",
    description=(
        "Indica si el servicio está funcionando y si la base de datos responde. "
        "Devuelve 200 si todo funciona y 503 si la base de datos no está disponible."
    ),
)
def health(response: Response) -> HealthResponse:
    """Informa si el servicio funciona y si la base de datos responde.

    Devuelve HTTP 200 cuando todo funciona y HTTP 503 (Service Unavailable)
    cuando no se puede acceder a la base de datos.

    Args:
        response (Response): Respuesta saliente, usada para fijar el código HTTP.

    Returns:
        HealthResponse: Estado del servicio y de la conexión con la base de datos.
    """
    if is_database_connected():
        return HealthResponse(status="ok", database="connected")

    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(status="error", database="disconnected")
