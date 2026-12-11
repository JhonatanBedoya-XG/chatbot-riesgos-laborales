"""HTTP endpoints (controllers) of the API.

Each function receives the request, calls the logic it needs and turns the
result into an HTTP response. Business logic does not live here.
"""

from fastapi import APIRouter, Response, status

from app.database import is_database_connected
from app.schemas import HealthResponse

router = APIRouter()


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
