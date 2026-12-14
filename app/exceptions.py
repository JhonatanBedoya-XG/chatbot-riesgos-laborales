"""Business errors of the application.

The service layer raises these exceptions and the routes translate them into
HTTP responses. This keeps the business logic free of HTTP details.
"""


class InvalidRoleError(Exception):
    """Raised when a role is not defined in config.yaml."""


class UserAlreadyExistsError(Exception):
    """Raised when trying to create a user whose username is already taken."""


class UserNotFoundError(Exception):
    """Raised when a username does not exist in the database."""


class ChatbotServiceError(Exception):
    """Raised when the model provider fails or returns an unusable answer."""


class ChatbotConfigError(Exception):
    """Raised when the model provider or its API key is not configured on the server."""


class StorageError(Exception):
    """Raised when the question and answer cannot be saved in the database."""
