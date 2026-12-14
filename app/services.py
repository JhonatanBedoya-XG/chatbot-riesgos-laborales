"""Lógica de negocio del chatbot: usuarios, preguntas e historial.

Las funciones de este módulo no saben nada de HTTP. Reciben una sesión de base
de datos y valores simples, y devuelven un resultado o lanzan un error de
app.exceptions con los detalles necesarios para diagnosticarlo.
"""

import logging
from typing import Optional

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlmodel import Session, col, select

from app.config_loader import settings
from app.exceptions import (
    InvalidRoleError,
    RoleNotConfiguredError,
    StorageError,
    UserAlreadyExistsError,
    UserNotFoundError,
)
from app.models import Message, User
from app.openai_client import get_chatbot_answer

logger = logging.getLogger(__name__)


def find_user(session: Session, username: str) -> Optional[User]:
    """Busca un usuario por su nombre.

    Args:
        session (Session): Sesión de base de datos abierta.
        username (str): Nombre del usuario que se busca.

    Returns:
        Optional[User]: El usuario, o None si nadie tiene ese nombre.
    """
    return session.exec(select(User).where(User.username == username)).first()


def get_user(session: Session, username: str) -> User:
    """Devuelve un usuario que debe existir.

    Args:
        session (Session): Sesión de base de datos abierta.
        username (str): Nombre del usuario.

    Returns:
        User: El usuario guardado en la base de datos.

    Raises:
        UserNotFoundError: Si ningún usuario tiene ese nombre.
    """
    user = find_user(session, username)
    if user is None:
        raise UserNotFoundError(
            f"El usuario '{username}' no existe. Créalo primero con /init_user",
            {"username": username},
        )
    return user


def create_user(session: Session, username: str, role: str) -> User:
    """Guarda un usuario nuevo con el rol del chatbot indicado.

    Args:
        session (Session): Sesión de base de datos abierta.
        username (str): Nombre del usuario nuevo; no debe existir todavía.
        role (str): Rol del chatbot; debe ser una clave de ``chatbot.roles`` en config.yaml.

    Returns:
        User: El usuario guardado, con el id que le asignó la base de datos.

    Raises:
        InvalidRoleError: Si el rol no está definido en config.yaml.
        UserAlreadyExistsError: Si ya existe un usuario con ese nombre.
        StorageError: Si la base de datos no puede guardar el usuario.
    """
    available_roles = list(settings["chatbot"]["roles"])
    if role not in available_roles:
        raise InvalidRoleError(
            f"El rol '{role}' no existe. Roles disponibles: {', '.join(available_roles)}",
            {"role": role, "available_roles": available_roles},
        )

    if find_user(session, username) is not None:
        raise UserAlreadyExistsError(
            f"El usuario '{username}' ya existe", {"username": username}
        )

    user = User(username=username, role=role)
    session.add(user)
    try:
        session.commit()
    except IntegrityError as error:
        # Dos peticiones simultáneas pueden pasar la comprobación anterior; la
        # restricción UNIQUE rechaza la segunda, que sigue siendo un duplicado.
        session.rollback()
        raise UserAlreadyExistsError(
            f"El usuario '{username}' ya existe", {"username": username}
        ) from error
    except SQLAlchemyError as error:
        # Cualquier otro fallo de la base de datos (por ejemplo, el archivo
        # bloqueado): se deshace el cambio pendiente y se informa con claridad.
        session.rollback()
        logger.exception("No se pudo guardar el usuario '%s'", username)
        raise StorageError(
            "No se pudo guardar el usuario",
            {"operation": "create_user", "username": username, "reason": type(error).__name__},
        ) from error
    # refresh() recarga la fila para tener el id que generó la base de datos.
    session.refresh(user)

    logger.info("Usuario '%s' creado con el rol '%s'", username, role)
    return user


def ask_chatbot(session: Session, username: str, question: str) -> Message:
    """Hace una pregunta al chatbot con el rol del usuario y guarda el intercambio.

    La respuesta solo se guarda si el modelo responde, así el historial nunca
    tiene preguntas sin respuesta.

    Args:
        session (Session): Sesión de base de datos abierta.
        username (str): Nombre del usuario que pregunta; debe existir.
        question (str): Texto que el usuario quiere preguntar.

    Returns:
        Message: La pregunta y la respuesta guardadas.

    Raises:
        UserNotFoundError: Si el usuario no existe.
        RoleNotConfiguredError: Si el rol del usuario se quitó de config.yaml.
        ChatbotConfigError: Si el proveedor del modelo o su API key no están configurados.
        ChatbotServiceError: Si no se puede obtener la respuesta del proveedor.
        StorageError: Si la base de datos no puede guardar el intercambio.
    """
    user = get_user(session, username)

    # El rol era válido al crear el usuario, pero config.yaml pudo cambiar después.
    system_prompt = settings["chatbot"]["roles"].get(user.role)
    if system_prompt is None:
        raise RoleNotConfiguredError(
            f"El rol '{user.role}' del usuario '{username}' ya no está configurado",
            {"username": username, "role": user.role},
        )

    answer = get_chatbot_answer(system_prompt, question)

    message = Message(username=username, question=question, response=answer)
    session.add(message)
    try:
        session.commit()
        session.refresh(message)
    except SQLAlchemyError as error:
        # El modelo ya respondió, pero la base de datos falló: se deshace el
        # cambio pendiente y se informa con claridad en vez de romperse.
        session.rollback()
        logger.exception("No se pudo guardar la respuesta para '%s'", username)
        raise StorageError(
            "No se pudo guardar la respuesta en el historial",
            {"operation": "save_message", "username": username, "reason": type(error).__name__},
        ) from error

    logger.info("Pregunta de '%s' respondida y guardada", username)
    return message


def get_history(session: Session, username: str) -> list[Message]:
    """Devuelve las preguntas y respuestas de un usuario, de la más antigua a la más reciente.

    Args:
        session (Session): Sesión de base de datos abierta.
        username (str): Nombre del usuario; debe existir.

    Returns:
        list[Message]: Los mensajes del usuario; vacía si nunca preguntó nada.

    Raises:
        UserNotFoundError: Si el usuario no existe.
    """
    # Se comprueba primero para que un usuario inexistente reciba 404 y no un historial vacío.
    get_user(session, username)

    statement = select(Message).where(Message.username == username).order_by(col(Message.id))
    return list(session.exec(statement).all())
