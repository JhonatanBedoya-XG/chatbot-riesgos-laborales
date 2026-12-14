"""Configura el módulo estándar de logging para toda la aplicación."""

import logging


def setup_logging(level: str, log_format: str) -> None:
    """Define el nivel y el formato de línea de los logs de la aplicación.

    Tras llamar a esta función, cualquier módulo puede obtener su propio logger
    con ``logging.getLogger(__name__)`` y sus mensajes usarán esta configuración.

    Args:
        level (str): Nivel mínimo que se muestra, por ejemplo "INFO" o "DEBUG".
        log_format (str): Cadena de formato de cada línea de log.

    Raises:
        ValueError: Si ``level`` no es un nombre de nivel de logging válido.
    """
    logging.basicConfig(level=level.upper(), format=log_format)
