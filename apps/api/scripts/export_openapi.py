"""Escreve o contrato da API, de onde saem os tipos do front (make tipos)."""

import json
import sys
from pathlib import Path

from app.core.config import Settings
from app.main import create_app

if __name__ == "__main__":
    schema = create_app(Settings(app_env="test")).openapi()
    Path(sys.argv[1]).write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", "utf-8")
