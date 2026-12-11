"""Entry point of the application: builds the FastAPI app.

Run it with: uvicorn app.main:app --reload
"""

import logging

from fastapi import FastAPI

from app.config_loader import settings
from app.database import init_db
from app.logging_setup import setup_logging
from app.routes import router

setup_logging(settings["logging"]["level"], settings["logging"]["format"])
logger = logging.getLogger(__name__)

# Tables are created when the module is loaded, before the first request.
init_db()

app = FastAPI(
    title=settings["app"]["title"],
    description=settings["app"]["description"],
    version=settings["app"]["version"],
)
app.include_router(router)

logger.info("Application started")
