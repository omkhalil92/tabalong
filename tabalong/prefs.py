"""Persistent user preferences stored as JSON in the platform config directory."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir

from .resolver import DEFAULT_MIN_VOTES, DEFAULT_PREFERENCE_CHAIN

logger = logging.getLogger(__name__)

_CONFIG_DIR = Path(user_config_dir("TabAlong", appauthor=False))
_PREFS_FILE = _CONFIG_DIR / "prefs.json"

DEFAULTS: dict[str, Any] = {
    # Ordered list of tab types to try; first match wins.
    "preference_chain": DEFAULT_PREFERENCE_CHAIN,
    # Minimum vote count before a tab is considered.
    "min_votes": DEFAULT_MIN_VOTES,
    # "follow" = auto-navigate on track change; "manual" = wait for user click.
    "mode": "follow",
    # True = load tab in the app webview; False = open default browser.
    "use_webview": True,
    # Instrument filter applied during ranking (None = any).
    "instrument": None,
}


class Prefs:
    def __init__(self) -> None:
        self._data: dict[str, Any] = dict(DEFAULTS)
        self._load()

    # ------------------------------------------------------------------

    def _load(self) -> None:
        if _PREFS_FILE.exists():
            try:
                on_disk = json.loads(_PREFS_FILE.read_text())
                self._data.update(on_disk)
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Could not read prefs (%s) — using defaults", exc)

    def save(self) -> None:
        try:
            _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            _PREFS_FILE.write_text(json.dumps(self._data, indent=2))
        except OSError as exc:
            logger.warning("Could not save prefs: %s", exc)

    # ------------------------------------------------------------------

    @property
    def preference_chain(self) -> list[str]:
        return list(self._data["preference_chain"])

    @preference_chain.setter
    def preference_chain(self, value: list[str]) -> None:
        self._data["preference_chain"] = value

    @property
    def min_votes(self) -> int:
        return int(self._data["min_votes"])

    @min_votes.setter
    def min_votes(self, value: int) -> None:
        self._data["min_votes"] = value

    @property
    def mode(self) -> str:
        return str(self._data["mode"])

    @mode.setter
    def mode(self, value: str) -> None:
        assert value in ("follow", "manual")
        self._data["mode"] = value

    @property
    def use_webview(self) -> bool:
        return bool(self._data["use_webview"])

    @use_webview.setter
    def use_webview(self, value: bool) -> None:
        self._data["use_webview"] = value

    @property
    def instrument(self) -> str | None:
        return self._data.get("instrument")

    @instrument.setter
    def instrument(self, value: str | None) -> None:
        self._data["instrument"] = value
