"""Fixtures compartidas de pytest: un cliente de pruebas con una base en memoria aislada.

pytest carga este archivo automáticamente y deja sus fixtures disponibles para
todas las pruebas de la carpeta.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app import database
from app.database import get_session

# app.main ejecuta init_db() al importarse. Apuntar antes el motor del módulo a
# una base de datos en memoria evita que las pruebas creen o abran el archivo
# real database.db. Esto debe ocurrir antes de importar app.main.
database.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)

from app.main import app  # pylint: disable=wrong-import-position  # noqa: E402


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Crea un cliente de pruebas cuyos endpoints usan una base de datos en memoria nueva.

    Cada prueba recibe una base de datos vacía, así que las pruebas no se afectan
    entre sí ni afectan al archivo real database.db.

    Yields:
        TestClient: Cliente para enviar peticiones HTTP a la aplicación sin un servidor.
    """
    # "sqlite://" es una base de datos en memoria. StaticPool reutiliza una sola
    # conexión; de lo contrario, cada conexión nueva vería una base vacía distinta.
    test_engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(test_engine)

    def get_test_session() -> Iterator[Session]:
        """Entrega una sesión ligada a la base de datos en memoria."""
        with Session(test_engine) as session:
            yield session

    # Los endpoints que dependen de get_session reciben la sesión de pruebas.
    app.dependency_overrides[get_session] = get_test_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def fake_openai(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reemplaza la llamada a OpenAI por un simulacro que responde al instante.

    services.py importó get_chatbot_answer en su propio espacio de nombres, así
    que el simulacro debe colocarse allí y no en openai_client.

    Args:
        monkeypatch (pytest.MonkeyPatch): utilidad de pytest que deshace el
            reemplazo cuando termina la prueba.
    """

    def fake_answer(system_prompt: str, question: str) -> str:
        """Devuelve una respuesta predecible sin llamar a OpenAI."""
        return f"Fake answer to: {question}"

    monkeypatch.setattr("app.services.get_chatbot_answer", fake_answer)
