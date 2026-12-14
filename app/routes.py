"""HTTP endpoints (controllers) of the API.

Each function receives the request, calls the logic it needs and turns the
result into an HTTP response. Business logic does not live here.
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlmodel import Session

from app.database import get_session, is_database_connected
from app.exceptions import (
    ChatbotConfigError,
    ChatbotServiceError,
    InvalidRoleError,
    StorageError,
    UserAlreadyExistsError,
    UserNotFoundError,
)
from app.schemas import (
    AskRequest,
    AskResponse,
    HealthResponse,
    HistoryItem,
    HistoryResponse,
    InitUserRequest,
    InitUserResponse,
)
from app.services import ask_chatbot, create_user, get_history

router = APIRouter()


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
        400: {"description": "El rol no existe"},
        409: {"description": "El nombre de usuario ya está en uso"},
        500: {"description": "No se pudo guardar el usuario"},
    },
)
def init_user(
    request: InitUserRequest, session: Session = Depends(get_session)
) -> InitUserResponse:
    """Create a user and assign the chatbot role it will talk to.

    If no role is sent, the default role from config.yaml is used.

    Args:
        request (InitUserRequest): Username and optional role.
        session (Session): Database session injected by FastAPI.

    Returns:
        InitUserResponse: Confirmation with the saved username and role.

    Raises:
        HTTPException: 400 if the role does not exist, 409 if the user exists,
            500 if the user cannot be saved.
    """
    try:
        user = create_user(session, request.username, request.role)
    except InvalidRoleError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except UserAlreadyExistsError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))
    except StorageError as error:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(error))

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
        "la pregunta y la respuesta en su historial."
    ),
    responses={
        404: {"description": "El usuario no existe"},
        500: {"description": "Rol, proveedor o API key sin configurar, o no se pudo guardar"},
        502: {"description": "El proveedor del modelo no pudo responder"},
    },
)
def ask(request: AskRequest, session: Session = Depends(get_session)) -> AskResponse:
    """Send a question to the chatbot and return its answer.

    The chatbot answers with the role assigned to the user, and the question
    and answer are saved in the user's history.

    Args:
        request (AskRequest): Username and question.
        session (Session): Database session injected by FastAPI.

    Returns:
        AskResponse: The question and the chatbot answer.

    Raises:
        HTTPException: 404 if the user does not exist; 500 if the user's
            role, the model provider or its API key is not configured, or
            the exchange cannot be saved; 502 if the provider fails.
    """
    try:
        message = ask_chatbot(session, request.username, request.message)
    except UserNotFoundError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))
    except (InvalidRoleError, ChatbotConfigError) as error:
        # The request is fine; the server configuration is not, hence 500.
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(error))
    except ChatbotServiceError as error:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(error))
    except StorageError as error:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(error))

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
    responses={404: {"description": "El usuario no existe"}},
)
def history(username: str, session: Session = Depends(get_session)) -> HistoryResponse:
    """Return every question and answer of a user, oldest first.

    Surrounding spaces are removed from the username, the same rule that
    /init_user and /ask apply.

    Args:
        username (str): Name of the user, taken from the URL.
        session (Session): Database session injected by FastAPI.

    Returns:
        HistoryResponse: The user's question-answer pairs.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    username = username.strip()
    try:
        messages = get_history(session, username)
    except UserNotFoundError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))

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
    """Report whether the service is running and the database is reachable.

    Returns HTTP 200 when everything works and HTTP 503 (Service
    Unavailable) when the database cannot be reached.

    Args:
        response (Response): Outgoing response, used to set the status code.

    Returns:
        HealthResponse: Service status and database connection status.
    """
    if is_database_connected():
        return HealthResponse(status="ok", database="connected")

    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(status="error", database="disconnected")
