"""Pruebas de los cuatro endpoints de la API, mediante peticiones HTTP a la aplicación."""

from types import SimpleNamespace

import httpx2
import pytest
from fastapi.testclient import TestClient
from openai import RateLimitError
from sqlalchemy.exc import OperationalError
from sqlmodel import Session

from app.config_loader import settings
from app.database import is_database_connected
from app.exceptions import ChatbotServiceError


# ---------- /health ----------


def test_health_reports_ok_when_database_is_reachable(client: TestClient) -> None:
    """El chequeo de salud responde 200 y 'connected' cuando la base de datos funciona."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}


def test_health_reports_503_when_database_is_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """El chequeo de salud responde 503 y 'disconnected' cuando la base de datos falla."""
    monkeypatch.setattr("app.routes.is_database_connected", lambda: False)

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "disconnected"}


def test_database_check_returns_false_when_connection_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un error de base de datos se captura y se informa como False en lugar de fallar."""

    def failing_connect() -> None:
        """Simula una base de datos que no se puede alcanzar."""
        raise OperationalError("SELECT 1", {}, Exception("database is down"))

    monkeypatch.setattr("app.database.engine", SimpleNamespace(connect=failing_connect))

    assert is_database_connected() is False


# ---------- /init_user ----------


def test_init_user_creates_user_with_default_role(client: TestClient) -> None:
    """Un usuario nuevo sin rol recibe el rol por defecto de config.yaml."""
    response = client.post("/init_user", json={"username": "ana"})

    assert response.status_code == 201
    assert response.json()["username"] == "ana"
    assert response.json()["role"] == "risk_expert"


def test_init_user_rejects_duplicate_username(client: TestClient) -> None:
    """Crear el mismo usuario dos veces devuelve 409 Conflict."""
    client.post("/init_user", json={"username": "ana"})

    response = client.post("/init_user", json={"username": "ana"})

    assert response.status_code == 409


def test_init_user_returns_409_when_duplicate_slips_past_the_check(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un duplicado que pasa la verificación previa (condición de carrera) se rechaza igual con 409.

    Se fuerza a find_user a responder "no encontrado", como ocurre cuando dos
    peticiones llegan al mismo tiempo; la restricción de unicidad de la base de
    datos debe detectarlo.
    """
    client.post("/init_user", json={"username": "ana"})
    monkeypatch.setattr("app.services.find_user", lambda session, username: None)

    response = client.post("/init_user", json={"username": "ana"})

    assert response.status_code == 409


def test_init_user_rejects_unknown_role(client: TestClient) -> None:
    """Un rol que no está en config.yaml devuelve 400 Bad Request."""
    response = client.post("/init_user", json={"username": "ana", "role": "chef"})

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "INVALID_ROLE"
    assert error["details"] == {"role": "chef", "available_roles": ["risk_expert"]}


@pytest.mark.parametrize("username", ["Jhonatan David", "José Peña", "maría.josé", "ana_99"])
def test_init_user_accepts_compound_and_accented_names(client: TestClient, username: str) -> None:
    """Los nombres compuestos con un espacio, tildes y ñ son nombres de usuario válidos."""
    response = client.post("/init_user", json={"username": username})

    assert response.status_code == 201
    assert response.json()["username"] == username


@pytest.mark.parametrize("username", ["ana/maria", "ana  maria", "ana@mail", "ana\tmaria"])
def test_init_user_rejects_invalid_username(client: TestClient, username: str) -> None:
    """Barras, espacios dobles, tabulaciones o símbolos fallan la validación con una regla clara."""
    response = client.post("/init_user", json={"username": username})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    problem = error["details"]["errors"][0]
    assert problem["field"] == "username"
    assert "un solo espacio" in problem["problem"]


def test_init_user_rejects_username_longer_than_50(client: TestClient) -> None:
    """50 caracteres es el límite; uno más devuelve 422."""
    assert client.post("/init_user", json={"username": "a" * 50}).status_code == 201
    assert client.post("/init_user", json={"username": "b" * 51}).status_code == 422


@pytest.mark.usefixtures("fake_openai")
def test_surrounding_spaces_in_username_are_ignored(client: TestClient) -> None:
    """' ana ' es el mismo usuario que 'ana' en /init_user y /ask."""
    response = client.post("/init_user", json={"username": " ana "})

    assert response.status_code == 201
    assert response.json()["username"] == "ana"
    assert client.post("/init_user", json={"username": "ana"}).status_code == 409

    ask_response = client.post("/ask", json={"username": " ana ", "message": "Hello"})

    assert ask_response.status_code == 200
    assert ask_response.json()["username"] == "ana"


def test_init_user_returns_500_and_rolls_back_when_database_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un fallo de base de datos distinto de un duplicado devuelve 500 y revierte la transacción."""
    rollback_calls: list[bool] = []
    real_rollback = Session.rollback

    def failing_commit(self: Session) -> None:
        """Simula una base de datos que acepta la inserción pero falla al confirmarla."""
        self.flush()
        raise OperationalError("COMMIT", {}, Exception("database is locked"))

    def recording_rollback(self: Session) -> None:
        """Recuerda que el servicio revirtió la transacción y luego la revierte de verdad."""
        rollback_calls.append(True)
        real_rollback(self)

    monkeypatch.setattr(Session, "commit", failing_commit)
    monkeypatch.setattr(Session, "rollback", recording_rollback)
    response = client.post("/init_user", json={"username": "ana"})
    monkeypatch.undo()

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "STORAGE_ERROR"
    assert error["details"]["operation"] == "create_user"
    assert error["details"]["reason"] == "OperationalError"
    assert rollback_calls == [True]
    assert client.get("/history/ana").status_code == 404


# ---------- /ask ----------


@pytest.mark.usefixtures("fake_openai")
def test_ask_returns_answer_and_saves_it_in_history(client: TestClient) -> None:
    """Una pregunta devuelve la respuesta del chatbot y se guarda en el historial."""
    client.post("/init_user", json={"username": "ana"})

    response = client.post("/ask", json={"username": "ana", "message": "Is a helmet needed?"})

    assert response.status_code == 200
    assert response.json()["response"] == "Fake answer to: Is a helmet needed?"
    history = client.get("/history/ana").json()
    assert history["messages"] == [
        {"question": "Is a helmet needed?", "response": "Fake answer to: Is a helmet needed?"}
    ]


@pytest.mark.usefixtures("fake_openai")
def test_ask_returns_500_when_user_role_was_removed_from_config(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si config.yaml ya no tiene el rol del usuario, /ask responde 500."""
    client.post("/init_user", json={"username": "ana"})
    monkeypatch.delitem(settings["chatbot"]["roles"], "risk_expert")

    response = client.post("/ask", json={"username": "ana", "message": "Hello"})

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "ROLE_NOT_CONFIGURED"
    assert error["details"] == {"username": "ana", "role": "risk_expert"}


@pytest.mark.usefixtures("fake_openai")
def test_ask_rejects_unknown_user(client: TestClient) -> None:
    """Preguntar con un usuario que nunca se creó devuelve 404."""
    response = client.post("/ask", json={"username": "nobody", "message": "Hello"})

    assert response.status_code == 404


@pytest.mark.usefixtures("fake_openai")
def test_ask_rejects_whitespace_only_question(client: TestClient) -> None:
    """Una pregunta formada solo por espacios devuelve 422 y nunca se guarda."""
    client.post("/init_user", json={"username": "ana"})

    response = client.post("/ask", json={"username": "ana", "message": "    "})

    assert response.status_code == 422
    assert client.get("/history/ana").json()["messages"] == []


def test_ask_sends_the_system_prompt_of_the_user_role(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """El chatbot recibe el prompt del rol del usuario y la pregunta."""
    received: dict[str, str] = {}

    def recording_answer(system_prompt: str, question: str) -> str:
        """Recuerda lo que el servicio envió al chatbot."""
        received["system_prompt"] = system_prompt
        received["question"] = question
        return "Recorded"

    monkeypatch.setattr("app.services.get_chatbot_answer", recording_answer)
    client.post("/init_user", json={"username": "ana", "role": "risk_expert"})

    client.post("/ask", json={"username": "ana", "message": "Is a harness needed?"})

    assert received["system_prompt"] == settings["chatbot"]["roles"]["risk_expert"]
    assert received["question"] == "Is a harness needed?"


@pytest.mark.usefixtures("fake_openai")
def test_ask_rejects_message_longer_than_2000(client: TestClient) -> None:
    """2000 caracteres es el límite; uno más devuelve 422."""
    client.post("/init_user", json={"username": "ana"})

    ok = client.post("/ask", json={"username": "ana", "message": "a" * 2000})
    too_long = client.post("/ask", json={"username": "ana", "message": "a" * 2001})

    assert ok.status_code == 200
    assert too_long.status_code == 422


@pytest.mark.usefixtures("fake_openai")
def test_ask_returns_500_and_saves_nothing_when_database_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si el guardado falla tras la respuesta de OpenAI, la API responde 500 y revierte."""
    client.post("/init_user", json={"username": "ana"})
    rollback_calls: list[bool] = []
    real_rollback = Session.rollback

    def failing_commit(self: Session) -> None:
        """Simula una base de datos que acepta la inserción pero falla al confirmarla."""
        self.flush()
        raise OperationalError("COMMIT", {}, Exception("database is locked"))

    def recording_rollback(self: Session) -> None:
        """Recuerda que el servicio revirtió la transacción y luego la revierte de verdad."""
        rollback_calls.append(True)
        real_rollback(self)

    monkeypatch.setattr(Session, "commit", failing_commit)
    monkeypatch.setattr(Session, "rollback", recording_rollback)
    response = client.post("/ask", json={"username": "ana", "message": "Hello"})
    monkeypatch.undo()

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "STORAGE_ERROR"
    assert error["details"]["operation"] == "save_message"
    assert rollback_calls == [True]
    assert client.get("/history/ana").json()["messages"] == []


def test_ask_returns_500_when_model_provider_is_not_configured(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un proveedor desconocido es un error de configuración: 500 y no se guarda nada."""
    client.post("/init_user", json={"username": "ana"})
    monkeypatch.setenv(settings["llm"]["provider_env_var"], "unknown")

    response = client.post("/ask", json={"username": "ana", "message": "Hello"})

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "PROVIDER_NOT_CONFIGURED"
    assert error["details"]["provider"] == "unknown"
    assert client.get("/history/ana").json()["messages"] == []


def test_ask_returns_502_and_saves_nothing_when_openai_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si OpenAI falla, la API responde 502 y el historial queda vacío."""

    def failing_answer(system_prompt: str, question: str) -> str:
        """Simula un fallo de OpenAI."""
        raise ChatbotServiceError("El servicio del chatbot no está disponible en este momento")

    monkeypatch.setattr("app.services.get_chatbot_answer", failing_answer)
    client.post("/init_user", json={"username": "ana"})

    response = client.post("/ask", json={"username": "ana", "message": "Hello"})

    assert response.status_code == 502
    assert client.get("/history/ana").json()["messages"] == []


# ---------- /history/{username} ----------


@pytest.mark.usefixtures("fake_openai")
def test_history_ignores_spaces_around_username(client: TestClient) -> None:
    """El historial de ' ana ' es el historial de 'ana', igual que en los otros endpoints."""
    client.post("/init_user", json={"username": "ana"})

    response = client.get("/history/%20ana%20")

    assert response.status_code == 200
    assert response.json()["username"] == "ana"


def test_history_is_empty_for_new_user(client: TestClient) -> None:
    """Un usuario que nunca preguntó nada tiene el historial vacío."""
    client.post("/init_user", json={"username": "ana"})

    response = client.get("/history/ana")

    assert response.status_code == 200
    assert response.json() == {"username": "ana", "messages": []}


@pytest.mark.usefixtures("fake_openai")
def test_history_lists_messages_oldest_first(client: TestClient) -> None:
    """El historial conserva el orden en que se hicieron las preguntas."""
    client.post("/init_user", json={"username": "ana"})
    client.post("/ask", json={"username": "ana", "message": "First"})
    client.post("/ask", json={"username": "ana", "message": "Second"})

    response = client.get("/history/ana")

    questions = [item["question"] for item in response.json()["messages"]]
    assert questions == ["First", "Second"]


def test_history_rejects_unknown_user(client: TestClient) -> None:
    """Pedir el historial de un usuario que no existe devuelve 404."""
    response = client.get("/history/nobody")

    assert response.status_code == 404


# ---------- Formato de los errores ----------


def test_errors_share_one_format_with_code_message_details_and_path(client: TestClient) -> None:
    """Todo cuerpo de error tiene las mismas claves, para que los clientes lo traten igual."""
    response = client.get("/history/nadie")

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "USER_NOT_FOUND",
            "message": "El usuario 'nadie' no existe. Créalo primero con /init_user",
            "details": {"username": "nadie"},
            "path": "/history/nadie",
        }
    }


def test_validation_errors_list_every_field_in_spanish(client: TestClient) -> None:
    """Una petición con varios problemas informa cada campo con una explicación en español."""
    response = client.post("/ask", json={"message": "a" * 2001})

    assert response.status_code == 422
    problems = {item["field"]: item for item in response.json()["error"]["details"]["errors"]}
    assert problems["username"]["problem"] == "Es obligatorio."
    assert "2000" in problems["message"]["problem"]
    # El valor recibido se recorta para que el error nunca repita textos enormes.
    assert len(problems["message"]["received"]) == 100


def test_invalid_json_body_is_reported_clearly(client: TestClient) -> None:
    """Un cuerpo JSON mal formado devuelve 422 con una explicación del problema."""
    response = client.post(
        "/init_user", content="{username: ana,}", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    problem = response.json()["error"]["details"]["errors"][0]
    assert problem["problem"] == "El cuerpo de la petición no es un JSON válido."


def test_unknown_route_uses_the_common_error_format(client: TestClient) -> None:
    """Una ruta que no existe devuelve 404 ROUTE_NOT_FOUND."""
    response = client.get("/no-existe")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ROUTE_NOT_FOUND"


def test_wrong_method_returns_405_and_keeps_the_allow_header(client: TestClient) -> None:
    """GET sobre una ruta solo POST devuelve 405 e indica qué métodos son válidos."""
    response = client.get("/ask")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "METHOD_NOT_ALLOWED"
    assert response.headers["allow"] == "POST"


def test_unexpected_error_returns_500_without_internal_details(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un error que nadie previó devuelve 500 INTERNAL_ERROR; el traceback queda en el log."""

    def broken_answer(system_prompt: str, question: str) -> str:
        """Simula un error de programación imprevisto."""
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr("app.services.get_chatbot_answer", broken_answer)
    # Sin esta opción el cliente de pruebas volvería a lanzar el error en lugar de
    # devolver la respuesta 500, como hace un servidor real.
    safe_client = TestClient(client.app, raise_server_exceptions=False)
    safe_client.post("/init_user", json={"username": "ana"})

    response = safe_client.post("/ask", json={"username": "ana", "message": "Hello"})

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "INTERNAL_ERROR"
    assert error["details"] == {"error_type": "RuntimeError"}
    assert "secret" not in response.text


def test_provider_rate_limit_reaches_the_client_as_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un error de cuota del proveedor atraviesa todas las capas como 503 PROVIDER_RATE_LIMITED."""

    class RateLimitedClient:
        """Reemplaza al cliente de OpenAI y siempre responde 429."""

        def __init__(self, **kwargs: object) -> None:
            """Acepta las opciones del cliente y prepara un create() que falla."""
            request = httpx2.Request("POST", "https://provider.test/chat/completions")
            response = httpx2.Response(429, request=request)

            def create(**create_kwargs: object) -> object:
                """Falla como un proveedor cuya cuota está agotada."""
                raise RateLimitError("quota exceeded", response=response, body=None)

            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

    monkeypatch.delenv(settings["llm"]["provider_env_var"], raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.openai_client.OpenAI", RateLimitedClient)
    client.post("/init_user", json={"username": "ana"})

    response = client.post("/ask", json={"username": "ana", "message": "Hello"})

    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "PROVIDER_RATE_LIMITED"
    assert error["details"]["upstream_status"] == 429
    assert "test-key" not in response.text
    assert client.get("/history/ana").json()["messages"] == []
