# TickTangle

[![Synthetic checks](https://github.com/sogoyalz/TickTangle/actions/workflows/synthetic.yml/badge.svg?branch=main)](https://github.com/sogoyalz/TickTangle/actions/workflows/synthetic.yml)

**A C++20 order book engine for Nasdaq ITCH 5.0 that traces a late quote back to the work that delayed it.**

When several stocks share one worker, a burst in one can delay another until its price is already out of date. TickTangle rebuilds the order book, replays the same updates through shared and separate queues, and shows which delays came from sharing.

### [▶ Try the live demo](https://ticktangle.vercel.app/)

It runs in the browser on generated data, with nothing to install.

[![Synthetic opening session showing the price chart, order book and event stream](docs/images/synthetic-replay.png)](https://ticktangle.vercel.app/workspace.html#replay)

## Highlights

- **Order book engine.** Decodes ITCH 5.0 messages and rebuilds displayed orders and price levels in C++20.
- **28–41 ns per book update.** Median on an Apple M5 with small synthetic books. [How this was measured](#performance).
- **Multithreaded replay.** Moves updates from a producer to its workers through bounded single-producer, single-consumer ring buffers.
- **Cause of delay.** Separates misses caused by sharing a worker from those that would happen anyway.
- **Independent checks.** Python reference code recomputes books and quote outcomes and compares them with the C++ results.
- **Tested in CI.** GCC and Clang builds treat warnings as errors. The Clang build adds fuzzing with sanitizers.

## How it works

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

The browser demo runs a JavaScript version of the queue model. The native engine is separate and also supports [multithreaded replay](src/replay/) for measuring timing on a particular machine.

| Component | Purpose |
| --- | --- |
| [C++ engine](src/) | Decode messages, rebuild books, simulate queues and measure native replay |
| [Python analysis](python/) | Check reference books, compare worker assignments and score quote outcomes |
| [Browser workspace](website/) | Explore replays, queue delays and worker placement |
| [Desktop source](desktop/) | Build the synthetic Mac app or run the historical viewer with authorized data |
| [Tests](tests/) | Exercise the decoder, book, simulation and integration using generated inputs |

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

## Quick start

**In the browser:** open the [live demo](https://ticktangle.vercel.app/), or open `website/index.html` from a checkout to run it offline.

1. In **Replay**, choose **Queue burst** and step through updates to watch the best bid and ask change.
2. In **Dashboard**, select **Recoverable misses** and choose a chart interval to jump to a delayed quote.
3. In **Interference → FIFO editor**, compare F3 and F15. In one example, removing either rival alone still leaves the quote late.

**On a Mac:** build the [offline app](desktop/macos/README.md) on macOS 13 or newer. There is no notarized download yet.

## Build and test

You need a Git checkout, a C++20 compiler, CMake 3.21 or newer, zlib, and Python 3 with NumPy and h5py.

```sh
PYTHON=$(command -v python3)
cmake -S . -B build/release -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE="$PYTHON"
cmake --build build/release --parallel 4
ctest --test-dir build/release --output-on-failure
"$PYTHON" -B -m unittest discover -s pilot
"$PYTHON" -B -m unittest discover -s python/oracle
"$PYTHON" -B tools/repo_guard.py
```

See the [development notes](docs/DEVELOPMENT.md) for source archives, coverage and native experiment checks, and the [browser guide](website/README.md) for packaging the demo.

## Performance

| Order books | Message mix | Median per update | Range of run medians |
| ---: | --- | ---: | ---: |
| 1 | Original | 28.3 ns | 26.8–31.1 ns |
| 1 | Alternate | 38.9 ns | 36.6–54.1 ns |
| 64 | Original | 30.2 ns | 28.4–32.7 ns |
| 64 | Alternate | 40.7 ns | 38.6–43.5 ns |

Measured on December 28, 2026 across 30 launches of `build/release/native_timing` on an Apple M5 laptop running other work. Each launch reports the median of nine samples. An update includes finding the book, changing it, and reading the best bid and ask. Decoding, file reads and queueing are excluded. Books start with two orders, so larger books may be slower. See the [benchmark notes](benchmarks/README.md).

## Limits

- The queue simulation uses an assumed processing cost. It does not measure production latency or trading profitability.
- The repository and demo contain generated data only. Historical replay needs market data you are authorized to use.
- The studies here do not establish that one way of assigning stocks to workers is consistently better.

## Further reading

- [Replay format](docs/replay_receipt.md), [placement methods](docs/placement_baselines.md) and [synthetic study guide](docs/synthetic_rehearsal.md)
- [Hardware qualification](docs/native_development_gate.md) and [private control center](tools/CONTROL_CENTER.md)
- [Frozen protocol](docs/analysis_protocol_v1.md), kept byte for byte, so its older links to the [design documents](docs/design/README.md) no longer resolve
- [Security policy](SECURITY.md)

## License

The code is available under the [MIT License](LICENSE). Market data is not included and remains subject to its provider's terms.

Built by [Sourav Goyal](https://github.com/sogoyalz)
