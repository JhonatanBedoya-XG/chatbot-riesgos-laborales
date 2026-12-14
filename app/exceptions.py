"""Errores propios de la aplicación.

Cada error sabe qué código HTTP le corresponde, tiene un código estable para
programas (por ejemplo ``USER_NOT_FOUND``) y puede llevar detalles para
diagnosticar el problema. La capa de servicios los lanza y un único manejador
(app/error_handlers.py) los convierte en una respuesta JSON uniforme, así la
lógica de negocio no depende de HTTP.
"""

from typing import Any, Optional


class AppError(Exception):
    """Error base de la aplicación, del que heredan todos los demás.

    Attributes:
        status_code (int): Código HTTP con el que se responde.
        code (str): Código estable del error, pensado para programas.
        message (str): Explicación en español, pensada para personas.
        details (dict[str, Any]): Datos adicionales para diagnosticar el error.
    """

    status_code: int = 500
    code: str = "INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        details: Optional[dict[str, Any]] = None,
        code: Optional[str] = None,
        status_code: Optional[int] = None,
    ) -> None:
        """Crea el error con su mensaje y, si se indican, sus detalles.

        Args:
            message (str): Explicación del error en español.
            details (Optional[dict[str, Any]]): Datos para diagnosticar el error.
            code (Optional[str]): Reemplaza el código por defecto de la clase.
            status_code (Optional[int]): Reemplaza el código HTTP por defecto.
        """
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code


class InvalidRoleError(AppError):
    """El rol pedido al crear un usuario no existe en config.yaml (400)."""

    status_code = 400
    code = "INVALID_ROLE"


class UserNotFoundError(AppError):
    """No existe ningún usuario con ese nombre (404)."""

    status_code = 404
    code = "USER_NOT_FOUND"


class UserAlreadyExistsError(AppError):
    """Ya existe un usuario con ese nombre (409)."""

    status_code = 409
    code = "USER_ALREADY_EXISTS"


class RoleNotConfiguredError(AppError):
    """El rol que tiene guardado el usuario ya no está en config.yaml (500).

    La petición es correcta: el problema es la configuración del servidor.
    """

    status_code = 500
    code = "ROLE_NOT_CONFIGURED"


class ChatbotConfigError(AppError):
    """El proveedor del modelo o su API key no están configurados (500)."""

    status_code = 500
    code = "PROVIDER_NOT_CONFIGURED"


class StorageError(AppError):
    """La base de datos no pudo guardar los datos (500)."""

    status_code = 500
    code = "STORAGE_ERROR"


class ChatbotServiceError(AppError):
    """El proveedor del modelo falló o devolvió una respuesta inservible.

    Por defecto responde 502, pero cada caso concreto (timeout, cuota agotada,
    key rechazada, etc.) indica su propio código y código HTTP al crearse.
    """

    status_code = 502
    code = "PROVIDER_ERROR"
