"""Unit tests for the UG resolver.

Tests cover rank_results() directly against a saved fixture.  No network calls.
The _extract_results() HTML parser is tested with a synthetic html snippet.
"""
import json
import os

import pytest

from tabalong.resolver import (
    ResolvedTab,
    _extract_results,
    _normalize_type,
    rank_results,
    search_url,
)

FIXTURE_PATH = os.path.join(os.path.dirname(__file__), "fixtures", "ug_results.json")


@pytest.fixture()
def results():
    with open(FIXTURE_PATH) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# _normalize_type
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("Official", "Pro Tab"),
    ("official tab", "Pro Tab"),
    ("Guitar Pro", "Pro Tab"),
    ("Pro", "Pro Tab"),
    ("Chords", "Chords"),
    ("Ukulele Chords", "Ukulele"),
    ("Bass Tab", "Bass"),
    ("Drum Tab", "Drums"),
    ("Power Tab", "Power"),
    ("Tab", "Tab"),
    ("tab", "Tab"),
])
def test_normalize_type(raw, expected):
    assert _normalize_type(raw) == expected


# ---------------------------------------------------------------------------
# rank_results — preference chain
# ---------------------------------------------------------------------------

def test_pro_tab_wins_when_first_in_chain(results):
    tab = rank_results(results, preference_chain=["Pro Tab", "Chords", "Tab"])
    assert tab is not None
    assert tab.tab_type == "Pro Tab"
    assert "official" in tab.url


def test_falls_back_to_chords_when_no_official(results):
    no_official = [r for r in results if "official" not in r["type"].lower()]
    tab = rank_results(no_official)
    assert tab is not None
    assert tab.tab_type == "Chords"


def test_chords_ranked_by_rating_then_votes(results):
    # Remove Official; the top Chords entry should be id=2 (votes=450, rating=4.8)
    no_official = [r for r in results if r["type"] != "Official"]
    tab = rank_results(no_official)
    assert tab is not None
    assert tab.tab_type == "Chords"
    assert tab.votes == 450
    assert tab.rating == pytest.approx(4.8)


def test_low_vote_chord_excluded(results):
    # id=5 has only 10 votes and should never win even though rating=4.9
    # With Official removed, id=2 (450 votes) should still beat id=5.
    no_official = [r for r in results if r["type"] != "Official"]
    tab = rank_results(no_official, min_votes=25)
    assert tab is not None
    assert tab.votes >= 25


def test_falls_back_to_tab_when_no_chords(results):
    no_official_or_chords = [
        r for r in results if r["type"] not in ("Official", "Chords")
    ]
    tab = rank_results(no_official_or_chords)
    assert tab is not None
    assert tab.tab_type == "Tab"


def test_returns_none_when_nothing_matches(results):
    # Preference chain that contains no types present in results.
    tab = rank_results(results, preference_chain=["Drums"])
    # Fixture has no drums with enough votes; should return None.
    # (Drum Tab isn't in the fixture at all.)
    assert tab is None


def test_custom_preference_chain(results):
    # Ask for Bass before Chords.
    tab = rank_results(results, preference_chain=["Bass", "Chords", "Tab"])
    assert tab is not None
    assert tab.tab_type == "Bass"


def test_pro_tab_bypasses_min_votes(results):
    # Pro Tab (official) has votes=0 in fixture but should still win when first.
    tab = rank_results(results, preference_chain=["Pro Tab", "Chords", "Tab"], min_votes=1000)
    assert tab is not None
    assert tab.tab_type == "Pro Tab"


def test_empty_results_returns_none():
    assert rank_results([]) is None


def test_resolved_tab_has_all_fields(results):
    tab = rank_results(results)
    assert isinstance(tab, ResolvedTab)
    assert tab.url.startswith("https://")
    assert tab.song_name != ""
    assert tab.artist_name != ""


# ---------------------------------------------------------------------------
# _extract_results — HTML parser
# ---------------------------------------------------------------------------

def test_extract_results_from_synthetic_html(results):
    import json
    payload = {"store": {"page": {"data": {"results": results}}}}
    html = (
        f'<html><body>'
        f'<div class="js-store" data-content=\'{json.dumps(payload)}\'></div>'
        f'</body></html>'
    )
    extracted = _extract_results(html)
    assert extracted is not None
    assert len(extracted) == len(results)


def test_extract_results_returns_none_on_missing_div():
    assert _extract_results("<html><body>no store here</body></html>") is None


def test_extract_results_returns_none_on_bad_json():
    html = '<div class="js-store" data-content="not-json"></div>'
    assert _extract_results(html) is None


def test_extract_results_returns_none_on_wrong_structure():
    import json
    payload = {"unexpected": "structure"}
    html = f'<div class="js-store" data-content=\'{json.dumps(payload)}\'></div>'
    assert _extract_results(html) is None


# ---------------------------------------------------------------------------
# search_url fallback
# ---------------------------------------------------------------------------

def test_search_url_contains_query():
    url = search_url("Oasis Wonderwall")
    assert "ultimate-guitar.com" in url
    assert "Oasis" in url or "Oasis+Wonderwall" in url or "Oasis%20Wonderwall" in url


def test_search_url_encodes_special_chars():
    url = search_url("AC/DC Back in Black")
    assert "/" not in url.split("?")[1]  # slash must be encoded in query string
