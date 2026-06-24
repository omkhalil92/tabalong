"""Query normalization: strip junk from now-playing metadata before searching UG.

The cleaning pipeline runs on the track title only; the artist is handled
separately (take the primary credit, drop featured artists).
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .now_playing.base import Track

# --- title cleaning -----------------------------------------------------------

# Parenthetical and bracket blocks: (Remastered 2011), [Bonus Track], etc.
_PAREN_RE = re.compile(r"\s*\([^)]*\)", re.IGNORECASE)
_BRACKET_RE = re.compile(r"\s*\[[^\]]*\]", re.IGNORECASE)

# Dash-separated suffix keywords found at the end of many streaming titles.
_SUFFIX_KEYWORDS = "|".join(
    [
        r"\d{4}",               # bare year
        "remastered",
        "remaster",
        "live",
        "single version",
        "album version",
        "radio edit",
        "radio version",
        "extended mix",
        "extended version",
        r"extended$",
        "mix",
        "version",
        "bonus track",
        "explicit",
        "clean",
        "original",
        "acoustic",
        "demo",
        "instrumental",
        "mono",
        "stereo",
        "deluxe",
        "anniversary",
        "edition",
    ]
)
# Matches " - <keyword> <anything>" at end of title.
# The first word after the dash must be a keyword; trailing words (e.g. "Live Aid",
# "Live at Wembley") are stripped too, since the keyword is the trigger.
_SUFFIX_RE = re.compile(
    r"\s*[-–]\s*(?:" + _SUFFIX_KEYWORDS + r")(?:\s+.+)?\s*$",
    re.IGNORECASE,
)

# Featured artist in title: "feat. X", "ft. X", "featuring X"
_FEAT_IN_TITLE_RE = re.compile(
    r"\s*(?:feat\.|ft\.|featuring)\s+.+$", re.IGNORECASE
)

# --- artist cleaning ----------------------------------------------------------

# Split on common separators to grab only the primary credit.
_ARTIST_SPLIT_RE = re.compile(
    r"\s*,\s*|\s+&\s+|\s+and\s+|\s+x\s+|\s+feat\.\s+|\s+ft\.\s+|\s+featuring\s+",
    re.IGNORECASE,
)


# --- public API ---------------------------------------------------------------


def normalize_title(title: str) -> str:
    """Return a cleaned version of the track title suitable for UG search."""
    t = _PAREN_RE.sub("", title)
    t = _BRACKET_RE.sub("", t)
    # Strip suffix clauses iteratively (e.g. "- 2011 Remastered Version")
    while True:
        stripped = _SUFFIX_RE.sub("", t)
        if stripped == t:
            break
        t = stripped
    t = _FEAT_IN_TITLE_RE.sub("", t)
    return " ".join(t.split())


def normalize_artist(artist: str) -> str:
    """Return the primary artist credit, dropping features and collaborators."""
    parts = _ARTIST_SPLIT_RE.split(artist, maxsplit=1)
    return parts[0].strip()


def build_query(track: "Track") -> str:
    """Build the UG search string from a Track."""
    artist = normalize_artist(track.artist)
    title = normalize_title(track.title)
    return f"{artist} {title}".strip()
