"""Conexión a la base de datos: creación del motor y de las tablas, sesiones y chequeo de salud."""

import logging
from collections.abc import Iterator

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, SQLModel, create_engine

# Se importa para que SQLModel registre las tablas User y Message antes de
# ejecutar create_all(); sin esta importación no se crearía ninguna tabla.
from app import models  # pylint: disable=unused-import
from app.config_loader import settings

logger = logging.getLogger(__name__)

DATABASE_URL: str = settings["database"]["url"]

# SQLite solo permite usar una conexión desde el hilo que la creó. FastAPI
# ejecuta los endpoints síncronos en un pool de hilos, por lo que esta
# verificación debe desactivarse; cada petición sigue teniendo su propia sesión.
# Otras bases de datos no aceptan este argumento, así que solo se envía a SQLite.
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL, echo=settings["database"]["echo"], connect_args=connect_args
)


def init_db() -> None:
    """Crea en la base de datos todas las tablas que aún no existen.

    Las tablas existentes y sus datos no se modifican, así que es seguro llamar
    a esta función cada vez que arranca la aplicación.
    """
    SQLModel.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """Entrega una sesión de base de datos para una petición y la cierra al terminar.

    FastAPI llama a esta función mediante ``Depends``: el código anterior a
    ``yield`` se ejecuta antes del endpoint, y al salir del bloque ``with`` se
    cierra la sesión cuando la respuesta está lista, incluso si hubo un error.

    Yields:
        Session: Una sesión abierta, que se cierra automáticamente al terminar la petición.
    """
    with Session(engine) as session:
        yield session


def is_database_connected() -> bool:
    """Comprueba que la base de datos responde a una consulta trivial.

    Returns:
        bool: True si la consulta ``SELECT 1`` se ejecuta, False si no se puede
        alcanzar la base de datos.
    """
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        # Solo se capturan errores de base de datos: un chequeo de salud debe
        # informar el problema en lugar de fallar, y los errores inesperados
        # deben seguir saliendo a la superficie.
        logger.exception("Falló el chequeo de salud de la base de datos")
        return False
