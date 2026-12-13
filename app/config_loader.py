"""Load the application configuration from config.yaml and the .env file.

The YAML file is read once, when this module is first imported, and the
result is exposed as the ``settings`` dictionary so every module shares the
same configuration. Secrets are not in the YAML: they are loaded from the
.env file into environment variables.
"""

from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# config.yaml lives in the project root, one folder above this file (app/).
CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"


def load_config(config_path: Path) -> dict[str, Any]:
    """Read a YAML configuration file and return its content.

    Args:
        config_path (Path): Location of the YAML file to read.

    Returns:
        dict[str, Any]: The configuration as nested dictionaries.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the file does not contain a YAML mapping (key: value).
    """
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    with config_path.open(encoding="utf-8") as config_file:
        # safe_load only builds basic types (dict, list, str...), never
        # arbitrary Python objects, so a malicious file cannot run code.
        config = yaml.safe_load(config_file)

    if not isinstance(config, dict):
        raise ValueError(f"Configuration file must contain key-value pairs: {config_path}")

    return config


# Copies the variables of .env (if the file exists) into os.environ.
# Variables already defined in the system are not overwritten.
load_dotenv()

settings = load_config(CONFIG_PATH)
