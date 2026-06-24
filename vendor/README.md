# vendor/

Bundled third-party helpers for macOS now-playing detection.

## Files

| File | Description |
|---|---|
| `run.pl` | Perl shim that loads the dylib and streams JSON events |
| `libMediaRemoteAdapter.dylib` | Swift/C wrapper around Apple's private MediaRemote framework |

## How it works

TabAlong runs:

```
perl vendor/run.pl vendor/libMediaRemoteAdapter.dylib loop
```

The process prints one JSON line per track event:

```json
{"payload": {"title": "Wonderwall", "artist": "Oasis", "album": "...",
             "bundleIdentifier": "com.spotify.client", "isPlaying": true}}
```

The sentinel string `NIL` (no quotes) means no media player is active.

## Updating / rebuilding

Source: https://github.com/ejbills/mediaremote-adapter

```bash
git clone https://github.com/ejbills/mediaremote-adapter /tmp/mra
cd /tmp/mra
swift build -c release
cp .build/release/libMediaRemoteAdapter.dylib /path/to/tabalong/vendor/
# run.pl lives in Sources/MediaRemoteAdapter/Resources/run.pl
cp Sources/MediaRemoteAdapter/Resources/run.pl /path/to/tabalong/vendor/
```

## Fragility note

The dylib wraps Apple's **private** MediaRemote framework.  A macOS update
can break it without warning.  TabAlong surfaces a clear error message when
this happens rather than silently doing nothing.  Check the upstream repo
for fixes; a TabAlong update with a rebuilt dylib is all that's needed.
