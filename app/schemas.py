"""Modelos de las peticiones y respuestas de la API.

Estas clases definen qué recibe y qué devuelve cada endpoint. FastAPI las usa
para validar los datos y para construir la documentación de Swagger. Están
separadas de las tablas de models.py a propósito: el contrato de la API puede
cambiar sin tocar las tablas, y al revés.
"""

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.config_loader import settings

# --- Regla del nombre de usuario -------------------------------------------
# Una "palabra" admite letras (incluidas tildes, ü y ñ), números y los
# símbolos . _ -  La barra "/" no se permite porque el nombre viaja dentro de
# la URL /history/{username} y la partiría en dos rutas.
USERNAME_WORD = r"[A-Za-z0-9ÁÉÍÓÚÜÑáéíóúüñ._-]+"

# El nombre es una palabra o varias separadas por UN solo espacio, para
# aceptar nombres compuestos: "ana", "Jhonatan David", "José Peña".
# ^ y $ obligan a que todo el texto cumpla la regla, no solo una parte.
USERNAME_PATTERN = rf"^{USERNAME_WORD}( {USERNAME_WORD})*$"

# Explicación de la regla para los mensajes de error de validación.
USERNAME_RULE = (
    "Usa letras (con tildes o ñ), números, '.', '_' o '-', con un solo espacio "
    "entre palabras. Ejemplos: 'ana', 'Jhonatan David', 'José Peña'."
)


class InitUserRequest(BaseModel):
    """Datos necesarios para crear un usuario.

    Attributes:
        username (str): Nombre único del usuario (1-50 caracteres).
        role (str): Rol del chatbot; por defecto el definido en config.yaml.
    """

    # Se quitan los espacios del inicio y del final antes de validar, así
    # " ana " se guarda y se encuentra como "ana" en todos los endpoints.
    model_config = ConfigDict(str_strip_whitespace=True)

    username: str = Field(
        min_length=1,
        max_length=50,
        pattern=USERNAME_PATTERN,
        description=f"Nombre único del usuario, de 1 a 50 caracteres. {USERNAME_RULE}",
        examples=["Jhonatan David"],
    )
    role: str = Field(
        default=settings["chatbot"]["default_role"],
        description="Rol del chatbot. Si no se envía, se usa el rol por defecto de config.yaml.",
        examples=[settings["chatbot"]["default_role"]],
    )


class InitUserResponse(BaseModel):
    """Confirmación de que el usuario se creó.

    Attributes:
        message (str): Confirmación legible para personas.
        username (str): Nombre del usuario creado.
        role (str): Rol asignado al usuario.
    """

    message: str = Field(description="Confirmación de la operación.")
    username: str = Field(description="Nombre del usuario creado.")
    role: str = Field(description="Rol asignado al usuario.")


class AskRequest(BaseModel):
    """Pregunta que se envía al chatbot.

    Attributes:
        username (str): Nombre de un usuario existente.
        message (str): Pregunta para el chatbot (1-2000 caracteres).
    """

    # Se quitan los espacios del inicio y del final antes de validar, así un
    # mensaje formado solo por espacios queda vacío y se rechaza con 422.
    model_config = ConfigDict(str_strip_whitespace=True)

    username: str = Field(
        min_length=1,
        max_length=50,
        pattern=USERNAME_PATTERN,
        description="Nombre de un usuario creado antes con /init_user.",
        examples=["Jhonatan David"],
    )
    message: str = Field(
        min_length=1,
        max_length=2000,
        description="Pregunta para el chatbot, de 1 a 2000 caracteres.",
        examples=["¿Qué elementos de protección necesito para trabajar en alturas?"],
    )


class AskResponse(BaseModel):
    """Respuesta del chatbot a una pregunta.

    Attributes:
        username (str): Nombre del usuario que preguntó.
        question (str): Pregunta enviada.
        response (str): Respuesta generada por el chatbot.
    """

    username: str = Field(description="Nombre del usuario que preguntó.")
    question: str = Field(description="Pregunta enviada.")
    response: str = Field(description="Respuesta generada por el chatbot.")


class HistoryItem(BaseModel):
    """Un par pregunta-respuesta del historial.

    Attributes:
        question (str): Pregunta que hizo el usuario.
        response (str): Respuesta del chatbot.
    """

    question: str = Field(description="Pregunta que hizo el usuario.")
    response: str = Field(description="Respuesta del chatbot.")


class HistoryResponse(BaseModel):
    """Historial completo de un usuario.

    Attributes:
        username (str): Nombre del usuario.
        messages (list[HistoryItem]): Pares pregunta-respuesta, del más antiguo al más reciente.
    """

    username: str = Field(description="Nombre del usuario.")
    messages: list[HistoryItem] = Field(
        description="Preguntas y respuestas, de la más antigua a la más reciente."
    )


class HealthResponse(BaseModel):
    """Estado del servicio y de su conexión con la base de datos.

    Attributes:
        status (str): "ok" si todo funciona, "error" en caso contrario.
        database (str): "connected" o "disconnected".
    """

    status: str = Field(description='"ok" si todo funciona, "error" en caso contrario.')
    database: str = Field(description='"connected" o "disconnected".')


class ErrorInfo(BaseModel):
    """Información de un error, igual para todos los endpoints.

    Attributes:
        code (str): Código estable del error, pensado para programas.
        message (str): Explicación en español, pensada para personas.
        details (dict[str, Any]): Datos adicionales para diagnosticar el error.
        path (str): Ruta de la petición que falló.
    """

    code: str = Field(
        description="Código estable del error, pensado para programas.",
        examples=["USER_NOT_FOUND"],
    )
    message: str = Field(
        description="Explicación del error en español, pensada para personas.",
        examples=["El usuario 'ana' no existe. Créalo primero con /init_user"],
    )
    details: dict[str, Any] = Field(
        default_factory=dict,
        description="Datos adicionales para diagnosticar el error.",
        examples=[{"username": "ana"}],
    )
    path: Optional[str] = Field(
        default=None, description="Ruta de la petición que falló.", examples=["/ask"]
    )


class ErrorResponse(BaseModel):
    """Cuerpo de toda respuesta de error de la API.

    Attributes:
        error (ErrorInfo): Información del error.
    """

    error: ErrorInfo
