# TickTangle

**Replay an order book and trace a missed quote back to the work that delayed it.**

TickTangle reconstructs displayed orders from Nasdaq ITCH 5.0 messages. Its simulator compares two ways to process the same updates. Several instruments can share one worker, or each instrument can have its own queue. Step through both timelines to see whether another instrument delayed a quote until its price was already out of date.

[**Launch live synthetic demo**](https://ticktangle.vercel.app/) · [Browser guide](website/README.md) · [Desktop options](desktop/README.md) · [Build guide](tools/WORKSPACE.md) · [Security](SECURITY.md)

[![Synthetic opening session showing the price chart, order book and event stream](docs/images/synthetic-replay.png)](https://ticktangle.vercel.app/workspace.html#replay)

Built by [Sourav Goyal](https://github.com/sogoyalz) · [Explore the C++20 engine](src/) · [View automated checks](https://github.com/sogoyalz/TickTangle/actions/workflows/synthetic.yml)

## Quick start

For a guided tour, run `python3 -B website/showcase.py` from the repository root and open `build/showcase/index.html`. Drag the queue slider to change the competing job’s duration, then launch the full replay. Keep both generated HTML files together. The builder uses synthetic inputs only.

Open `website/index.html` from a local checkout in a modern browser. The three synthetic sessions run offline without a server, compiler or market data subscription.

1. Start with **Queue burst** in **Replay**. Step through updates and watch the best bid and ask change.
2. Open **Dashboard**, select **Recoverable misses** and choose a chart interval to jump to a delayed quote.
3. In **Interference → FIFO editor**, compare F3 and F15. Try removing one competing instrument at a time, then both. In one example, removing either rival alone leaves the quote late.

To package the browser demo, run either command from the repository root.

| Command | Output |
| --- | --- |
| `python3 -B website/bundle.py` | Single offline page at `build/TickTangle.html` |
| `python3 -B tools/portable_demo.py` | Extractable `build/TickTangle-synthetic.zip`. The builder refuses to overwrite an existing archive. |

## Why four nanoseconds matter

Run the terminal demo with Python 3 to see the queue calculations.

```sh
python3 -B pilot/demo.py
```

In the first synthetic example, updates for B and A arrive at 20 ns, with B first in the input. Each update takes 4 ns. A’s price changes again at 26 ns.

| Queue for A | Start | Finish | Outcome |
| --- | ---: | ---: | --- |
| Shared with B | 24 ns | 28 ns | Late by 2 ns |
| A alone | 20 ns | 24 ns | Early by 2 ns |

B adds **4 ns of waiting**. A meets its deadline in isolation, so this miss is **recoverable**. A miss is **intrinsic** if the quote still expires in its own queue. Finishing exactly at the deadline counts as late.

Each queue processes updates in arrival order. The simulator calculates `finish = max(arrival, previous finish) + service cost`.

## Desktop options

| Edition | What you can do | Availability |
| --- | --- | --- |
| [Browser replay](https://ticktangle.vercel.app/workspace.html#replay) | Explore three generated sessions and trace queue delays | Live now, no installation |
| [Mac app](desktop/macos/README.md) | Run the synthetic replay offline in a dedicated window | Build locally on macOS 13 or newer. No notarized download yet |
| [Historical viewer](desktop/README.md) | Compare recorded sessions and save views | Requires authorized local data and a prepared installation |

### Historical desktop replay

The [desktop viewer](desktop/product34/README.md) supports synchronized session comparisons, saved views and local performance monitoring. The [installation guide](desktop/README.md) covers building the native reader and installing version 1.0.5 on a prepared machine.

A fresh checkout includes the synthetic sessions. Historical replay also requires authorized local indexes, generated pages, matching release metadata and machine-specific settings. Keep these files and historical exports outside Git.

## How the engine works

```mermaid
flowchart TD
    A[ITCH 5.0 messages] --> B[C++20 decoder]
    B --> C[Displayed orders and price levels]
    C --> D[Shared worker FIFO]
    C --> E[Per-symbol FIFO]
    D --> F[Compare finishes with quote deadlines]
    E --> F
    F --> G[Python checks and paired analysis]
```

The browser runs a JavaScript simulation on generated sessions. The native engine also supports [multithreaded replay](src/replay/) for measuring host-dependent timing. The two paths answer different questions. The simulation isolates queue effects, while the native benchmarks measure execution on a particular machine.

## What is included

| Component | Purpose |
| --- | --- |
| [C++ engine](src/) | Decode ITCH 5.0, reconstruct displayed orders, simulate queues and measure native replay |
| [Python analysis](python/) | Check reference books, compare assignments and score paired quote outcomes |
| [Browser workspace](website/) | Explore synthetic replays, queue delays, rival removal and placement |
| [Desktop source](desktop/) | Build the synthetic Mac app or run the historical viewer with authorized inputs |
| [Tests](tests/) | Exercise decoder, book, simulation and integration behavior using generated inputs |

## Build and test

Use a Git checkout for development. For a full synthetic source archive run `git archive --format=tar HEAD -o ../ticktangle.tar` from a committed checkout, then extract into a fresh directory. Check that ARCHIVE_REVISION contains the expected 40-character commit ID. This label is for reproducibility, not authentication. Plain folder copies without Git metadata or an expanded revision cannot reproduce the study. The separately verified source pack uses its own manifest. Keep historical studies in a trusted checkout.

Use a C++20 compiler, CMake 3.21 or newer, zlib, threads, and Python 3 with NumPy, h5py, SQLite window functions and Warsaw time zone data. Select the Python environment containing those dependencies.

```sh
PYTHON=$(command -v python3)
cmake -S . -B build/release -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE="$PYTHON"
cmake --build build/release --parallel 4
ctest --test-dir build/release --output-on-failure
"$PYTHON" -B -m unittest discover -s pilot
"$PYTHON" -B -m unittest discover -s python/oracle
"$PYTHON" -B tools/repo_guard.py
```

### Native experiment checks

Run `"$PYTHON" -B tools/qualify_native.py build/release build/native-attempt-01` with a fresh destination. It retains raw launches, hashes and diagnostics even if the synthetic checks fail. A successful exporter exit alone cannot qualify a comparison. A failed gate withholds the comparison. Never pool passing subsets or overwrite failed attempts. Hardware qualification and market cost validation require separate evidence.

For two independent instrumented builds run `tools/coverage_review.py BUILD RAW NEW_REPORT` with Python and matching LLVM tools for each, followed by `tools/coverage_repeat.py REPORT1 REPORT2`. Inspect the warnings in both reports. Matching counter geometry does not imply matching hits.

## Limits and further reading

The simulated service cost is an assumption. Native timing depends on the host. The examples demonstrate queue mechanics and do not establish production latency, trading profitability or a consistent placement advantage. The amended December 17 replay remains separate from the original failed comparison.

- [Replay format](docs/replay_receipt.md), [placement methods](docs/placement_baselines.md) and [synthetic study guide](docs/synthetic_rehearsal.md)
- [Hardware qualification](docs/native_development_gate.md) and [private control center](tools/CONTROL_CENTER.md)
- [Frozen protocol](docs/analysis_protocol_v1.md) and [historical design documents](docs/design/README.md)
