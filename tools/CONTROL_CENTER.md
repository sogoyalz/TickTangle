# Private control center

On this Mac, double-click [WatchDownloads.command](WatchDownloads.command) to open the dashboard and watch Downloads for up to one hour. Keep the terminal window open. The monitor exits after all five development dates pass or the time window expires. A scan already started may finish later. Control-C stops the watcher. Run the same command again to resume. Only one process at a time can write to the same output folder.

From the repository root with the project Python environment, the equivalent commands are

```sh
umask 077
P=build/wselob-venv/bin/python
"$P" -B tools/control_center.py scan
"$P" -B tools/control_center.py --open scan --minutes 60
```

The default source is Downloads. Use `--source DIRECTORY` and `--output DIRECTORY` before the action to override either path. Omit `--open` outside macOS. Open `build/control-center/index.html` in a local browser with its sibling `status.js` present. The dashboard polls that file every two seconds. It has no web server, telemetry or remote dependencies. Keep the whole folder private. Do not serve it over HTTP. A stale timestamp warns about a stopped monitor.

## What is checked

Only the eight exact archive names from the [study checklist](../docs/remediation/NASDAQ_ACCESS_CHECKLIST.md) are considered. Unnamed browser downloads and partial suffixes stay invisible. The listed compressed sizes are pinned. A different size requires review. The scanner streams finished archives through gzip to EOF, caps expansion at 100 GiB, hashes the compressed and decompressed bytes separately and flags identical streams. It never saves expanded archives. This checks local integrity. It cannot prove provider authenticity, permission, complete ITCH framing or session date.

The draft inventory is regenerated locally. It intentionally has empty authorization and source identifiers. Make a separate reviewed copy before completing these fields. Never put account credentials in it. Reuse requires matching device, inode, size, modification and change times. Use `scan --recheck` to force a full re-read or retry a failure. Completed checks survive a restart. Interrupted files restart from byte zero. The attempts folder retains each failure and original result, including stale attempts detected when the next writer starts. A receipt from an incomplete attempt is not a result.

## Replay

Run the [build instructions](../README.md) first. Use a trusted local binary. For generated sessions only, run

```sh
"$P" -B tools/control_center.py demo --executable build/release/replay_rows
```

The native program replays all five shipped fixtures separately. The dashboard reads only completed, validated results. The replay selector shows earlier trials and the attempt filters include failures. Throughput counts messages per wall-clock second including native startup and writing the receipt. It appears after completion. Live rates describe bytes fed or validated jobs, with an ETA for the current stage only. A stage without a known total displays its name. The fixed 300 ns, two-worker model uses locate-based assignment. This standalone diagnostic does not replace the paired comparison, calibration or freeze procedures.

Only after obtaining and recording permission and completing the [pilot preflight](../docs/remediation/NASDAQ_ACCESS_CHECKLIST.md), use a reviewed single-day or full inventory with a separately recorded SHA-256. For the first day only, the invocation is

```sh
"$P" -B tools/control_center.py pilot --authorized --day 2025-12-08 \
  --inventory "$REVIEWED_INVENTORY" --pin "$INVENTORY_PIN" \
  --executable build/release/replay_rows
```

The explicit flag is the operator's attestation. The monitor cannot verify a license. Held-out dates are rejected by the pilot. It checks source digests and market markers, then replays and reconciles receipt counts. Reserve disk before launch. The defaults for historical runs are 20 GiB free on the output device and 4 GiB worker-group RSS. Change them with `--reserve-mib` and `--memory-mib` after sizing. Polling is best effort and can miss short spikes. Full historical runs require process monitoring. When the OS blocks process stats, inventory checks show the monitor's CPU time and peak RSS instead. Long runs can create large scratch and receipt files. Preserve failed attempts and inspect free space before retrying. Interrupted replay starts from the beginning of that session with a new attempt ID.

## Regression checks

```sh
"$P" -B -m unittest discover -s tools -p test_control_center.py
node tools/check_center_browser.cjs build/control-center/index.html
```

The browser check requires local Playwright and Chromium and at least one complete five-fixture demo as the latest replay batch. Run it while the monitor is idle. The checks exercise local loading, filters, progress, replay selection and narrow layouts.
