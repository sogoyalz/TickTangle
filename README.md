# TickTangle

TickTangle is an offline order-book replay tool. Step through exchange messages, inspect a price change, and see how sharing a worker with another instrument can make a quote expire before processing finishes.

[Browser walkthrough](website/README.md) · [Desktop v1.0](desktop/README.md) · [Build guide](tools/WORKSPACE.md) · [Security and data handling](SECURITY.md)

## Try it without market data

Open [website/index.html](website/index.html) locally, or build a single offline page with Python 3. Run this from the repository root.

```sh
python3 -B website/bundle.py
```

For an offline ZIP, run `python3 -B tools/portable_demo.py` once and extract `build/TickTangle-synthetic.zip`. The builder refuses to overwrite a previous archive.

Open `build/TickTangle.html`. Choose a synthetic session and step through the book. In **Interference → FIFO editor**, compare F3 and F15. Removing one competing instrument can rescue a quote in one example, while the other requires removing both.

For a terminal walkthrough, run `python3 -B pilot/demo.py`. Each job finishes at `max(arrival, previous finish) + service cost`. A quote expires if its finish reaches or passes the next price change. Comparing the shared queue with a separate queue per instrument identifies misses that isolation could prevent.

## What is included

| Component | Purpose |
| --- | --- |
| [C++ engine](src/) | Decode ITCH 5.0, reconstruct displayed orders, simulate queues and measure native replay |
| [Python analysis](python/) | Check reference books, compare assignments and score paired quote outcomes |
| [Browser workspace](website/) | Explore synthetic replays, queue delays, rival removal and placement |
| [Desktop source](desktop/) | Reconstruct selected historical windows, compare sessions, save views and monitor local performance |
| [Tests](tests/) | Exercise decoder, book, simulation and integration behavior using generated inputs |

The private Mac installation uses authorized local indexes and generated pages. These stay outside Git. A fresh clone can run the synthetic demo and test suite. It cannot open the historical workspace without the matching private installation. See the [desktop user guide](desktop/product34/README.md).

## Build and test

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

## Limits and further reading

The simulated service cost is an assumption. Native timing depends on the host. The examples demonstrate queue mechanics and do not establish production latency, trading profitability or a consistent placement advantage. The amended December 17 replay remains separate from the original failed comparison.

- [Replay format](docs/replay_receipt.md), [placement methods](docs/placement_baselines.md) and [synthetic study guide](docs/synthetic_rehearsal.md)
- [Hardware qualification](docs/native_development_gate.md) and [private control center](tools/CONTROL_CENTER.md)
- [Frozen protocol](docs/analysis_protocol_v1.md) and [historical design documents](docs/design/README.md)
