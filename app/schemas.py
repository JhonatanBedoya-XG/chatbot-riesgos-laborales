"""Request and response models of the API.

These classes define what each endpoint receives and returns. FastAPI uses
them to validate the data and to build the Swagger documentation. They are
separate from the database tables in models.py on purpose: the API contract
can change without changing the tables, and vice versa.
"""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Status of the service and its database connection.

    Attributes:
        status (str): "ok" if everything works, "error" otherwise.
        database (str): "connected" or "disconnected".
    """

    status: str
    database: str
