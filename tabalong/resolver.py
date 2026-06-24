"""UG resolver: search Ultimate Guitar, parse the embedded JSON, pick the best tab.

The public entry point is `resolve(query)` which always returns a URL — either a
specific tab or the UG search-results page as a graceful fallback.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

UG_SEARCH_URL = "https://www.ultimate-guitar.com/search.php"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

DEFAULT_PREFERENCE_CHAIN: list[str] = ["Official", "Chords", "Tab"]
DEFAULT_MIN_VOTES: int = 25


@dataclass
class ResolvedTab:
    url: str
    tab_type: str
    rating: float
    votes: int
    song_name: str
    artist_name: str

    def __str__(self) -> str:
        return f"{self.tab_type} | ★{self.rating:.1f} ({self.votes} votes) — {self.url}"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _normalize_type(raw: str) -> str:
    """Map UG's freeform type strings to canonical names used in prefs."""
    t = (raw or "").lower()
    if "official" in t:
        return "Official"
    if "pro" in t:
        return "Official"  # Guitar Pro tabs rank alongside Official
    if "ukulele" in t or "uke" in t:
        return "Ukulele"
    if "bass" in t:
        return "Bass"
    if "drum" in t:
        return "Drums"
    if "power" in t:
        return "Power"
    if "chord" in t:
        return "Chords"
    if "tab" in t:
        return "Tab"
    return raw


def _extract_results(html: str) -> Optional[list[dict[str, Any]]]:
    """Pull the result list out of UG's embedded js-store JSON blob."""
    soup = BeautifulSoup(html, "html.parser")
    store = soup.find("div", class_="js-store")
    if not store:
        logger.warning("js-store div not found — UG may have changed their markup")
        return None

    raw = store.get("data-content")  # type: ignore[arg-type]
    if not raw:
        logger.warning("data-content attribute missing from js-store div")
        return None

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning("Failed to parse UG embedded JSON: %s", exc)
        return None

    try:
        results = data["store"]["page"]["data"]["results"]
    except (KeyError, TypeError):
        logger.warning("Unexpected UG JSON structure — no results key found")
        return None

    if not isinstance(results, list):
        return None

    return results


def rank_results(
    results: list[dict[str, Any]],
    preference_chain: list[str] | None = None,
    min_votes: int = DEFAULT_MIN_VOTES,
) -> Optional[ResolvedTab]:
    """Pick the best tab from a list of raw UG result dicts.

    Applies the user's preference chain, filters low-vote results, and within
    each type ranks by (rating desc, votes desc).
    """
    if preference_chain is None:
        preference_chain = DEFAULT_PREFERENCE_CHAIN

    by_type: dict[str, list[dict[str, Any]]] = {}
    for r in results:
        tab_type = _normalize_type(r.get("type", ""))
        votes = int(r.get("votes") or 0)
        url = r.get("tab_url", "")

        if not url:
            continue

        # Official tabs have no meaningful vote count — never filter them.
        if tab_type != "Official" and votes < min_votes:
            continue

        by_type.setdefault(tab_type, []).append(r)

    # Sort each bucket: best rating first, break ties by vote count.
    for bucket in by_type.values():
        bucket.sort(
            key=lambda r: (float(r.get("rating") or 0), int(r.get("votes") or 0)),
            reverse=True,
        )

    for preferred in preference_chain:
        bucket = by_type.get(preferred)
        if bucket:
            best = bucket[0]
            return ResolvedTab(
                url=best["tab_url"],
                tab_type=preferred,
                rating=float(best.get("rating") or 0),
                votes=int(best.get("votes") or 0),
                song_name=best.get("song_name", ""),
                artist_name=best.get("artist_name", ""),
            )

    return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def search_url(query: str) -> str:
    """UG search-results page URL for a query (used as the fallback)."""
    q = quote_plus(query)
    return f"{UG_SEARCH_URL}?title={q}&type=300&value={q}"


def resolve(
    query: str,
    preference_chain: list[str] | None = None,
    min_votes: int = DEFAULT_MIN_VOTES,
    timeout: float = 8.0,
) -> str:
    """Return the best matching UG tab URL for *query*.

    Always returns a valid URL:
    - Specific tab page on success.
    - UG search-results page on any failure (markup change, network error, no match).
    """
    fallback = search_url(query)

    try:
        resp = requests.get(
            UG_SEARCH_URL,
            params={"title": query, "type": 300, "value": query},
            headers=_HEADERS,
            timeout=timeout,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("UG search request failed: %s — falling back to search page", exc)
        return fallback

    results = _extract_results(resp.text)
    if results is None:
        logger.warning("Could not extract results — falling back to search page")
        return fallback

    tab = rank_results(results, preference_chain, min_votes)
    if tab and tab.url:
        logger.info("Resolved: %s", tab)
        return tab.url

    logger.info("No matching tab found — falling back to search page")
    return fallback
