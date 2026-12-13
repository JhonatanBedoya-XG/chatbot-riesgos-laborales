"""Request and response models of the API.

These classes define what each endpoint receives and returns. FastAPI uses
them to validate the data and to build the Swagger documentation. They are
separate from the database tables in models.py on purpose: the API contract
can change without changing the tables, and vice versa.
"""

from pydantic import BaseModel, Field

from app.config_loader import settings

# Letters, numbers, dot, dash and underscore only: the username is later used
# inside a URL (/history/{username}), so spaces or slashes would break it.
USERNAME_PATTERN = r"^[A-Za-z0-9._-]+$"


class InitUserRequest(BaseModel):
    """Data needed to create a user.

    Attributes:
        username (str): Unique name of the user (1-50 characters).
        role (str): Chatbot role; defaults to the one set in config.yaml.
    """

    username: str = Field(min_length=1, max_length=50, pattern=USERNAME_PATTERN)
    role: str = Field(default=settings["chatbot"]["default_role"])


class InitUserResponse(BaseModel):
    """Confirmation that a user was created.

    Attributes:
        message (str): Human-readable confirmation.
        username (str): Name of the created user.
        role (str): Role assigned to the user.
    """

    message: str
    username: str
    role: str


class HealthResponse(BaseModel):
    """Status of the service and its database connection.

    Attributes:
        status (str): "ok" if everything works, "error" otherwise.
        database (str): "connected" or "disconnected".
    """

    status: str
    database: str
