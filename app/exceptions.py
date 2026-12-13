"""Business errors of the application.

The service layer raises these exceptions and the routes translate them into
HTTP responses. This keeps the business logic free of HTTP details.
"""


class InvalidRoleError(Exception):
    """Raised when a role is not defined in config.yaml."""


class UserAlreadyExistsError(Exception):
    """Raised when trying to create a user whose username is already taken."""
