"""Database connection: engine creation, table creation and sessions."""

from collections.abc import Iterator

from sqlmodel import Session, SQLModel, create_engine

# Imported so SQLModel registers the User and Message tables before
# create_all() runs; without this import no tables would be created.
from app import models  # noqa: F401
from app.config_loader import settings

engine = create_engine(
    settings["database"]["url"],
    echo=settings["database"]["echo"],
    # SQLite only allows a connection to be used by the thread that created
    # it. FastAPI runs sync endpoints in a thread pool, so this check must be
    # disabled; each request still gets its own session.
    connect_args={"check_same_thread": False},
)


def init_db() -> None:
    """Create every table that does not exist yet in the database.

    Existing tables and their data are left untouched, so it is safe to call
    this function every time the application starts.
    """
    SQLModel.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """Provide a database session for one request and close it afterwards.

    FastAPI calls this function through ``Depends``: the code before
    ``yield`` runs before the endpoint, and leaving the ``with`` block closes
    the session once the response is ready, even if an error happened.

    Yields:
        Session: An open session, closed automatically when the request ends.
    """
    with Session(engine) as session:
        yield session
