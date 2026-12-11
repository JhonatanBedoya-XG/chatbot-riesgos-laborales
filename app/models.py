"""Database tables of the application, defined as SQLModel classes.

Each class with ``table=True`` becomes a table in SQLite, and each attribute
becomes a column.
"""

from typing import Optional

from sqlmodel import Field, SQLModel


class User(SQLModel, table=True):
    """A chatbot user and the role the chatbot plays for them.

    Attributes:
        id (Optional[int]): Primary key, assigned by the database on insert.
        username (str): Unique name that identifies the user.
        role (str): Name of the chatbot role, a key of ``chatbot.roles`` in config.yaml.
    """

    id: Optional[int] = Field(default=None, primary_key=True)
    # unique=True makes the database reject two users with the same name.
    username: str = Field(unique=True, index=True)
    role: str


class Message(SQLModel, table=True):
    """One question asked by a user and the answer the chatbot gave.

    Attributes:
        id (Optional[int]): Primary key, assigned by the database on insert.
        username (str): Name of the user who asked the question.
        question (str): Text the user sent.
        response (str): Text the chatbot answered.
    """

    id: Optional[int] = Field(default=None, primary_key=True)
    # Indexed because the history endpoint searches messages by username.
    username: str = Field(index=True)
    question: str
    response: str
