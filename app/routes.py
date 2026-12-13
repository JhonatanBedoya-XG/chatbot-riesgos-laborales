"""HTTP endpoints (controllers) of the API.

Each function receives the request, calls the logic it needs and turns the
result into an HTTP response. Business logic does not live here.
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlmodel import Session

from app.database import get_session, is_database_connected
from app.exceptions import InvalidRoleError, UserAlreadyExistsError
from app.schemas import HealthResponse, InitUserRequest, InitUserResponse
from app.services import create_user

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
