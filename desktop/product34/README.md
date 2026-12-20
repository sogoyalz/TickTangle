# TickTangle 1.0.2 · Private Mac edition

Open Open-TickTangle.command in this folder. Keep Terminal open. Stop with Control-C. Only run one launcher at a time. The browser connects to a temporary loopback address. Reopen through the launcher after stopping it.

## First replay

1. Under Jump to a replay, keep December 9, TSLA and 13:01 Eastern. Press Enter in the ticker field or select Open replay.
2. Wait for Verified, then step forward and backward. Save view stores your selection and current position. Return to Workspaces to resume it. If a minute is empty, choose a different minute in indexed replay.
3. Compare books synchronizes two sessions. Placement review shows modeled outcomes. Session explorer links to all eight December 2025 dates. December 17 remains amended and separate from the original failure.
4. Expand Replay performance in a visible second window to follow requests. Clear replay cache drops compressed replies. It leaves saved views, active replays and counters intact. Server and completed reader peaks are separate, exclude browser memory and must not be summed.

## Local files and recovery

The application lives in TickTangle/build/product34-1.0.2. It requires this Mac's system Python 3, the installed native reader, the existing product26 indexes and product29 workspace directory. It uses product29/workspace.sqlite for saved views and optional recent history. History starts off. Clear history removes recent entries only. Workspace metadata is local plaintext. Protect the account and private files. The application includes historical content and must stay private.

A launch checks application hashes, metadata, catalog bindings, index sizes and activity tables. Selected ranges and compressed blocks are checked on demand. The integrity checks detect accidental changes. They do not establish provider authenticity. If a check fails, restore matching files. Never regenerate hashes to silence an error.

Run `python3 -B bundle.py` in the upgraded installation to create a fresh private recovery directory. The archive includes only the checked runtime and release manifest. Logs, adjacent documents and test evidence are excluded. It excludes the workspace database, raw archives and large linked indexes. Check the archive against its adjacent SHA-256 file before extracting into a fresh sibling directory inside TickTangle/build. Keep product26 and product29 in place. The original product34 launcher remains available. This package is specific to the installed Mac and is not a signed standalone installer.

## Verification

Run /usr/bin/python3 -B verify_release.py from this folder. The release_test.py, storage_test.py, diagnostics.py, limits.py, check.py and measure.py scripts run with Python 3 and the existing project test dependencies. Browser checks run with sh browser.sh chromium and sh browser.sh webkit using isolated databases. The full Release build uses the existing wselob-venv interpreter for HDF5 support. Run `python3 -B hardening_test.py` in the installed directory to check position validation, cancellation, output limits and backup exclusions.

The server keeps the most recent 256 distinct replay selections in memory for position validation. Reload a stale view before saving. The reader stops on disconnect or timeout and limits native output to 64 MiB. The limit does not constrain total process memory.
