"""Carga la configuración de la aplicación desde config.yaml y el archivo .env.

El archivo YAML se lee una sola vez, cuando este módulo se importa por primera
vez, y el resultado se expone como el diccionario ``settings`` para que todos
los módulos compartan la misma configuración. Los secretos no están en el YAML:
se cargan desde el archivo .env como variables de entorno.
"""

from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# config.yaml está en la raíz del proyecto, una carpeta por encima de este archivo (app/).
CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"


def load_config(config_path: Path) -> dict[str, Any]:
    """Lee un archivo de configuración YAML y devuelve su contenido.

    Args:
        config_path (Path): Ubicación del archivo YAML que se va a leer.

    Returns:
        dict[str, Any]: La configuración como diccionarios anidados.

    Raises:
        FileNotFoundError: Si el archivo no existe.
        ValueError: Si el archivo no contiene un mapeo YAML (clave: valor).
    """
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    with config_path.open(encoding="utf-8") as config_file:
        # safe_load solo construye tipos básicos (dict, list, str...) y nunca
        # objetos arbitrarios de Python, así que un archivo malicioso no puede ejecutar código.
        config = yaml.safe_load(config_file)

    if not isinstance(config, dict):
        raise ValueError(f"Configuration file must contain key-value pairs: {config_path}")

    return config


# Copia las variables de .env (si el archivo existe) a os.environ.
# Las variables ya definidas en el sistema no se sobrescriben.
load_dotenv()

settings = load_config(CONFIG_PATH)
