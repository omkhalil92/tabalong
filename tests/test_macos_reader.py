"""Tests for the macOS now-playing reader.

Two levels:
1. Unit tests for _parse_event — no subprocess, no vendor files needed.
2. One integration smoke-test that invokes the real run.pl (skipped when the
   vendor files are absent, e.g. on Windows CI or before the dylib is built).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from tabalong.now_playing.base import Track
from tabalong.now_playing.macos import MacOSReader, _parse_event

VENDOR = Path(__file__).parent.parent / "vendor"
VENDOR_AVAILABLE = (VENDOR / "run.pl").exists() and (VENDOR / "libMediaRemoteAdapter.dylib").exists()


# ---------------------------------------------------------------------------
# _parse_event unit tests
# ---------------------------------------------------------------------------

def _payload(**kwargs) -> str:
    return json.dumps({"payload": kwargs})


def test_parse_event_standard_track():
    line = _payload(title="Wonderwall", artist="Oasis", album="(What's the Story) Morning Glory?",
                    bundleIdentifier="com.spotify.client", isPlaying=True)
    track = _parse_event(line)
    assert track is not None
    assert track.title == "Wonderwall"
    assert track.artist == "Oasis"
    assert track.album == "(What's the Story) Morning Glory?"
    assert track.source_app == "com.spotify.client"


def test_parse_event_nil_sentinel():
    assert _parse_event("NIL") is None
    assert _parse_event("NIL\n") is None


def test_parse_event_empty_line():
    assert _parse_event("") is None
    assert _parse_event("   ") is None


def test_parse_event_missing_title_returns_none():
    line = _payload(artist="Oasis", isPlaying=True)
    assert _parse_event(line) is None


def test_parse_event_empty_title_returns_none():
    line = _payload(title="", artist="Oasis")
    assert _parse_event(line) is None


def test_parse_event_non_json_returns_none():
    assert _parse_event("not json at all") is None
    assert _parse_event("{broken}") is None


def test_parse_event_flat_format_fallback():
    """Tolerate flat JSON in case a future adapter drops the payload wrapper."""
    line = json.dumps({"title": "Hotel California", "artist": "Eagles"})
    track = _parse_event(line)
    assert track is not None
    assert track.title == "Hotel California"
    assert track.artist == "Eagles"


def test_parse_event_uses_applicationName_as_fallback_source():
    line = _payload(title="Stairway to Heaven", artist="Led Zeppelin",
                    applicationName="Music")
    track = _parse_event(line)
    assert track is not None
    assert track.source_app == "Music"


def test_parse_event_bundleIdentifier_preferred_over_applicationName():
    line = _payload(title="T", artist="A",
                    bundleIdentifier="com.apple.Music",
                    applicationName="Music")
    track = _parse_event(line)
    assert track.source_app == "com.apple.Music"


# ---------------------------------------------------------------------------
# MacOSReader unit tests (mocked subprocess)
# ---------------------------------------------------------------------------

def test_reader_fires_on_change_callback():
    """Verify on_change fires when the adapter streams valid track lines.

    Uses a real OS pipe so stdout stays open until stop() terminates the
    process — prevents the 'exited unexpectedly' path from firing.
    """
    import os

    received: list[Track] = []
    error_msgs: list[str] = []

    reader = MacOSReader(vendor_dir=VENDOR)
    reader.set_error_callback(error_msgs.append)

    r_fd, w_fd = os.pipe()
    r_file = os.fdopen(r_fd, "r")
    w_file = os.fdopen(w_fd, "w")

    fake_proc = MagicMock()
    fake_proc.stdout = r_file
    fake_proc.stderr = MagicMock()
    fake_proc.stderr.read.return_value = ""

    def fake_terminate():
        # Closing the write end makes the reader's for-loop exit cleanly.
        try:
            w_file.close()
        except OSError:
            pass

    fake_proc.terminate = fake_terminate

    lines = [
        _payload(title="Wonderwall", artist="Oasis") + "\n",
        _payload(title="Wonderwall", artist="Oasis") + "\n",   # duplicate → ignored
        _payload(title="Hotel California", artist="Eagles") + "\n",
    ]

    with patch("tabalong.now_playing.macos.subprocess.Popen", return_value=fake_proc), \
         patch("tabalong.now_playing.macos.Path.exists", return_value=True):
        reader.start(received.append)

        for line in lines:
            w_file.write(line)
            w_file.flush()
            time.sleep(0.05)

        reader.stop()   # calls fake_terminate → closes pipe → read_lines exits

    time.sleep(0.1)
    assert received[0].title == "Wonderwall"
    assert received[1].title == "Hotel California"
    assert len(received) == 2
    assert error_msgs == []


def test_reader_ignores_nil_lines():
    received: list[Track] = []
    reader = MacOSReader(vendor_dir=VENDOR)

    fake_proc = MagicMock()
    fake_proc.stdout = iter(["NIL\n", _payload(title="Song", artist="Artist") + "\n"])
    fake_proc.stderr = MagicMock()
    fake_proc.stderr.read.return_value = ""
    fake_proc.terminate = MagicMock()

    with patch("tabalong.now_playing.macos.subprocess.Popen", return_value=fake_proc), \
         patch("tabalong.now_playing.macos.Path.exists", return_value=True):
        reader.start(received.append)
        time.sleep(0.3)
        reader.stop()

    assert len(received) == 1


def test_reader_calls_error_callback_when_run_pl_missing(tmp_path):
    errors: list[str] = []
    reader = MacOSReader(vendor_dir=tmp_path)  # empty dir
    reader.set_error_callback(errors.append)
    reader.start(lambda _: None)
    time.sleep(0.2)
    assert len(errors) == 1
    assert "run.pl" in errors[0] or "Required file" in errors[0]


def test_reader_calls_error_callback_on_launch_failure():
    errors: list[str] = []
    reader = MacOSReader(vendor_dir=VENDOR)
    reader.set_error_callback(errors.append)

    with patch("tabalong.now_playing.macos.subprocess.Popen", side_effect=OSError("exec failed")), \
         patch("tabalong.now_playing.macos.Path.exists", return_value=True):
        reader.start(lambda _: None)
        time.sleep(0.2)

    assert len(errors) == 1
    assert "exec failed" in errors[0] or "Failed to launch" in errors[0]


# ---------------------------------------------------------------------------
# Integration smoke-test (requires vendor files — skipped elsewhere)
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not VENDOR_AVAILABLE, reason="vendor/run.pl + dylib not present")
def test_run_pl_loop_starts_without_crashing():
    """run.pl loop should start and not immediately exit with an error.

    We can't assert a specific track (depends on what's playing) but we can
    confirm the process stays alive for at least a second and doesn't crash.
    """
    import subprocess as sp
    proc = sp.Popen(
        ["/usr/bin/perl", str(VENDOR / "run.pl"), str(VENDOR / "libMediaRemoteAdapter.dylib"), "loop"],
        stdout=sp.PIPE,
        stderr=sp.PIPE,
        text=True,
    )
    time.sleep(1.5)
    still_running = proc.poll() is None
    proc.terminate()
    proc.wait(timeout=3)

    if not still_running:
        stderr = proc.stderr.read() if proc.stderr else ""
        pytest.fail(f"run.pl exited early. stderr: {stderr}")
