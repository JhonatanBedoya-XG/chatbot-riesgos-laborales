"""HTTP endpoints (controllers) of the API.

Each function receives the request, calls the logic it needs and turns the
result into an HTTP response. Business logic does not live here.
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlmodel import Session

from app.database import get_session, is_database_connected
from app.exceptions import (
    ChatbotServiceError,
    InvalidRoleError,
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
    tags=["Users"],
    responses={
        400: {"description": "The role does not exist"},
        409: {"description": "The username is already taken"},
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
        HTTPException: 400 if the role does not exist, 409 if the user exists.
    """
    try:
        user = create_user(session, request.username, request.role)
    except InvalidRoleError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except UserAlreadyExistsError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))

    return InitUserResponse(
        message="User created successfully", username=user.username, role=user.role
    )


@router.post(
    "/ask",
    response_model=AskResponse,
    tags=["Chatbot"],
    responses={
        404: {"description": "The user does not exist"},
        500: {"description": "The user's role is no longer configured"},
        502: {"description": "OpenAI could not answer"},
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
        HTTPException: 404 if the user does not exist, 500 if the user's
            role is no longer configured, 502 if OpenAI fails.
    """
    try:
        message = ask_chatbot(session, request.username, request.message)
    except UserNotFoundError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))
    except InvalidRoleError as error:
        # The request is fine; the server configuration is not, hence 500.
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(error))
    except ChatbotServiceError as error:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(error))

    return AskResponse(
        username=message.username, question=message.question, response=message.response
    )


@router.get(
    "/history/{username}",
    response_model=HistoryResponse,
    tags=["Chatbot"],
    responses={404: {"description": "The user does not exist"}},
)
def history(username: str, session: Session = Depends(get_session)) -> HistoryResponse:
    """Return every question and answer of a user, oldest first.

    Args:
        username (str): Name of the user, taken from the URL.
        session (Session): Database session injected by FastAPI.

    Returns:
        HistoryResponse: The user's question-answer pairs.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    try:
        messages = get_history(session, username)
    except UserNotFoundError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))

    items = [
        HistoryItem(question=message.question, response=message.response) for message in messages
    ]
    return HistoryResponse(username=username, messages=items)


@router.get("/health", response_model=HealthResponse, tags=["Health"])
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
