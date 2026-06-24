from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, runtime_checkable, Protocol


@dataclass
class Track:
    title: str
    artist: str
    album: Optional[str] = None
    source_app: Optional[str] = None

    def identity(self) -> tuple[str, str]:
        """Canonical key used to detect song changes (case-insensitive)."""
        return (self.title.strip().lower(), self.artist.strip().lower())

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Track):
            return NotImplemented
        return self.identity() == other.identity()

    def display(self) -> str:
        return f"{self.title} — {self.artist}" if self.artist else self.title


@runtime_checkable
class NowPlayingReader(Protocol):
    def start(self, on_change: Callable[[Track], None]) -> None:
        """Begin watching; call on_change whenever a new track starts."""
        ...

    def stop(self) -> None:
        """Stop watching and release resources."""
        ...
