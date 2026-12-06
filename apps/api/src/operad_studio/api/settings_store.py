"""Persist user-adjustable runtime settings in the app config directory."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import ValidationError

from operad_studio.api.schemas import RuntimeSettings
from operad_studio.paths import get_paths

logger = logging.getLogger(__name__)


class SettingsStore:
    def __init__(self, defaults: RuntimeSettings) -> None:
        self.path = get_paths().config / "settings.json"
        self.defaults = defaults

    def load(self) -> RuntimeSettings:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                raw = {**self.defaults.model_dump(), **raw}
            return RuntimeSettings.model_validate(raw)
        except FileNotFoundError:
            return self.defaults
        except (OSError, json.JSONDecodeError, ValidationError, UnicodeError) as error:
            logger.warning("Could not read app settings from %s: %s", self.path, error)
            return self.defaults

    def save(self, settings: RuntimeSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=self.path.parent, delete=False
        ) as file:
            temporary = Path(file.name)
            try:
                file.write(settings.model_dump_json(indent=2) + "\n")
                file.close()
                temporary.replace(self.path)
            finally:
                temporary.unlink(missing_ok=True)
