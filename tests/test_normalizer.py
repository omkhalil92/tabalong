"""Unit tests for query normalization.

Each case represents a real-world now-playing title that would break a naive
UG search if sent verbatim.
"""
import pytest

from tabalong.normalizer import build_query, normalize_artist, normalize_title
from tabalong.now_playing.base import Track


# ---------------------------------------------------------------------------
# normalize_title
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    # Parenthetical remaster year
    ("Hotel California (Remastered 2013)", "Hotel California"),
    # Bracket bonus track tag
    ("Stairway to Heaven [2012 Remaster]", "Stairway to Heaven"),
    # Dash-separated remaster suffix
    ("Wish You Were Here - 2011 Remastered Version", "Wish You Were Here"),
    # Multiple suffixes in sequence
    ("Nothing Else Matters - Remastered - Live", "Nothing Else Matters"),
    # feat. in title
    ("Sweet Home Chicago feat. Eric Clapton", "Sweet Home Chicago"),
    # ft. variant
    ("Somebody That I Used to Know ft. Kimbra", "Somebody That I Used to Know"),
    # featuring variant
    ("Old Town Road featuring Billy Ray Cyrus", "Old Town Road"),
    # Live version
    ("Bohemian Rhapsody - Live Aid", "Bohemian Rhapsody"),
    # Single version
    ("Creep - Radio Edit", "Creep"),
    # Nothing to strip
    ("Wonderwall", "Wonderwall"),
    # Both bracket and dash suffix
    ("Black [Explicit] - Remastered", "Black"),
    # Demo suffix
    ("In Bloom - Demo", "In Bloom"),
    # Acoustic version
    ("Hurt - Acoustic", "Hurt"),
    # Year alone after dash
    ("Sweet Child O' Mine - 2018", "Sweet Child O' Mine"),
])
def test_normalize_title(raw: str, expected: str) -> None:
    assert normalize_title(raw) == expected


# ---------------------------------------------------------------------------
# normalize_artist
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    # Single artist — unchanged
    ("Oasis", "Oasis"),
    # Comma-separated collaboration → primary only
    ("Jay-Z, Kanye West", "Jay-Z"),
    # Ampersand
    ("Simon & Garfunkel", "Simon"),
    # feat. in artist field
    ("Robert Johnson feat. Eric Clapton", "Robert Johnson"),
    # ft. variant
    ("Drake ft. Lil Wayne", "Drake"),
    # x collaboration
    ("21 Savage x Metro Boomin", "21 Savage"),
])
def test_normalize_artist(raw: str, expected: str) -> None:
    assert normalize_artist(raw) == expected


# ---------------------------------------------------------------------------
# build_query (full round-trip)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("track, expected_query", [
    (
        Track("Hotel California (Remastered 2013)", "Eagles"),
        "Eagles Hotel California",
    ),
    (
        Track("Bohemian Rhapsody - Live Aid", "Queen"),
        "Queen Bohemian Rhapsody",
    ),
    (
        Track("Stairway to Heaven [2012 Remaster]", "Led Zeppelin"),
        "Led Zeppelin Stairway to Heaven",
    ),
    (
        Track("Wish You Were Here - 2011 Remastered Version", "Pink Floyd"),
        "Pink Floyd Wish You Were Here",
    ),
    (
        Track("Sweet Home Chicago feat. Eric Clapton", "Robert Johnson feat. Eric Clapton"),
        "Robert Johnson Sweet Home Chicago",
    ),
    (
        Track("Nothing Else Matters - Remastered", "Metallica"),
        "Metallica Nothing Else Matters",
    ),
    (
        Track("Wonderwall", "Oasis"),
        "Oasis Wonderwall",
    ),
])
def test_build_query(track: Track, expected_query: str) -> None:
    assert build_query(track) == expected_query
