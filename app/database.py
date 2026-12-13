"""Database connection: engine creation, table creation, sessions and health check."""

import logging
from collections.abc import Iterator

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, SQLModel, create_engine

# Imported so SQLModel registers the User and Message tables before
# create_all() runs; without this import no tables would be created.
from app import models  # pylint: disable=unused-import
from app.config_loader import settings

logger = logging.getLogger(__name__)

DATABASE_URL: str = settings["database"]["url"]

# SQLite only allows a connection to be used by the thread that created it.
# FastAPI runs sync endpoints in a thread pool, so this check must be disabled;
# each request still gets its own session. Other databases do not accept this
# argument, so it is only sent to SQLite.
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL, echo=settings["database"]["echo"], connect_args=connect_args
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


def is_database_connected() -> bool:
    """Check that the database answers a trivial query.

    Returns:
        bool: True if the query ``SELECT 1`` runs, False if the database
        cannot be reached.
    """
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        # Only database errors are caught: a health check must report the
        # problem instead of crashing, while unexpected bugs still surface.
        logger.exception("Database health check failed")
        return False
