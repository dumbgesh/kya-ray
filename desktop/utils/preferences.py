r"""
desktop/utils/preferences.py - Persistent user preferences stored in %LOCALAPPDATA%\Kya-Ray\preferences.json.

Provides atomic writes, schema validation, and graceful fallback to defaults if missing or corrupted.
Never stores preferences inside the installation directory or Windows Credential Manager.
"""

import json
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, Optional

from desktop.core.shortcut import DEFAULT_SHORTCUT_STRING, ShortcutValidationError, parse_shortcut


def get_preferences_path() -> Path:
    """Returns the canonical path to %LOCALAPPDATA%\\Kya-Ray\\preferences.json."""
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data and local_app_data.strip():
        base_dir = Path(local_app_data.strip())
    else:
        base_dir = Path.home() / "AppData" / "Local"
    return base_dir / "Kya-Ray" / "preferences.json"


class PreferencesManager:
    """Manages loading and atomic saving of user preferences."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path is not None else get_preferences_path()

    def _read_raw(self) -> Dict[str, Any]:
        """Reads existing JSON dictionary if present and valid; returns {} if missing or corrupt."""
        if not self.path.exists():
            return {}
        try:
            content = self.path.read_text(encoding="utf-8")
            data = json.loads(content)
            if isinstance(data, dict):
                return data
            print(
                f"[Warning] Preferences file {self.path} is not a JSON object; using defaults.",
                flush=True,
            )
        except Exception as exc:
            print(
                f"[Warning] Failed to parse preferences file {self.path}: {exc}; using defaults.",
                flush=True,
            )
        return {}

    def get_shortcut(self) -> str:
        """
        Returns the configured normalized shortcut string, or DEFAULT_SHORTCUT_STRING
        if the file is missing, corrupted, or contains an invalid shortcut.
        """
        data = self._read_raw()
        raw_shortcut = data.get("shortcut")
        if not isinstance(raw_shortcut, str) or not raw_shortcut.strip():
            return DEFAULT_SHORTCUT_STRING
        try:
            return parse_shortcut(raw_shortcut).display_name
        except ShortcutValidationError as exc:
            print(
                f"[Warning] Invalid saved shortcut '{raw_shortcut}': {exc}; falling back to default.",
                flush=True,
            )
            return DEFAULT_SHORTCUT_STRING

    def set_shortcut(self, shortcut: str) -> str:
        """
        Validates, normalizes, and atomically persists the shortcut preference.
        Preserves any unrelated keys in preferences.json.
        Raises ShortcutValidationError on invalid shortcut, or OSError on write failure.
        """
        spec = parse_shortcut(shortcut)
        data = self._read_raw()
        data["shortcut"] = spec.display_name

        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"

        fd, tmp_path = tempfile.mkstemp(
            prefix=".preferences-",
            suffix=".tmp",
            dir=str(self.path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, self.path)
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except OSError:
                pass
            raise

        return spec.display_name
