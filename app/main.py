"""Punto de entrada de la aplicación: construye la app de FastAPI.

Se ejecuta con: uvicorn app.main:app --reload
"""

import logging

from fastapi import FastAPI

from app.config_loader import settings
from app.database import init_db
from app.error_handlers import register_error_handlers
from app.logging_setup import setup_logging
from app.routes import router

setup_logging(settings["logging"]["level"], settings["logging"]["format"])
logger = logging.getLogger(__name__)

# Las tablas se crean al cargar el módulo, antes de la primera petición.
init_db()

app = FastAPI(
    title=settings["app"]["title"],
    description=settings["app"]["description"],
    version=settings["app"]["version"],
)
app.include_router(router)
# Todos los errores (propios, de validación, de rutas y no previstos) se
# responden con el mismo formato JSON y quedan registrados en el log.
register_error_handlers(app)

logger.info("Aplicación iniciada")
