"""Tablas de la base de datos de la aplicación, definidas como clases SQLModel.

Cada clase con ``table=True`` se convierte en una tabla de SQLite y cada
atributo se convierte en una columna.
"""

from typing import Optional

from sqlmodel import Field, SQLModel


class User(SQLModel, table=True):
    """Un usuario del chatbot y el rol que el chatbot adopta para él.

    Attributes:
        id (Optional[int]): Clave primaria, asignada por la base de datos al insertar.
        username (str): Nombre único que identifica al usuario.
        role (str): Nombre del rol del chatbot, una clave de ``chatbot.roles`` en config.yaml.
    """

    id: Optional[int] = Field(default=None, primary_key=True)
    # unique=True hace que la base de datos rechace dos usuarios con el mismo nombre.
    username: str = Field(unique=True, index=True)
    role: str


class Message(SQLModel, table=True):
    """Una pregunta hecha por un usuario y la respuesta que dio el chatbot.

    Attributes:
        id (Optional[int]): Clave primaria, asignada por la base de datos al insertar.
        username (str): Nombre del usuario que hizo la pregunta.
        question (str): Texto que envió el usuario.
        response (str): Texto con el que respondió el chatbot.
    """

    id: Optional[int] = Field(default=None, primary_key=True)
    # Tiene índice porque el endpoint de historial busca los mensajes por username.
    username: str = Field(index=True)
    question: str
    response: str
