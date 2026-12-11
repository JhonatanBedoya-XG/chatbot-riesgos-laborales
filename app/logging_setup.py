"""Configure the standard logging module for the whole application."""

import logging


def setup_logging(level: str, log_format: str) -> None:
    """Set the level and line format of the application logs.

    After calling this function, any module can get its own logger with
    ``logging.getLogger(__name__)`` and its messages will use this setup.

    Args:
        level (str): Minimum level to show, e.g. "INFO" or "DEBUG".
        log_format (str): Format string for each log line.

    Raises:
        ValueError: If ``level`` is not a valid logging level name.
    """
    logging.basicConfig(level=level.upper(), format=log_format)
