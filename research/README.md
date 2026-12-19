# Offline research executables

This separate project builds the exploratory replay tools on macOS with C++20, CommonCrypto, zlib and Python 3.9+. It has no market files, fitted assignments or results. Build from the repository root with a fresh output directory.

```sh
umask 077
cmake -S research -B build/research -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/research -j 4
ctest --test-dir build/research --output-on-failure
```

CTest generates tiny synthetic gzip streams locally. The main project and the original study validator are unchanged. Do not link these targets against the main order-book library. They compile the book with a private timing record layout. The grid carries eleven sets of finish times. The controls target carries 27 shared finish times.

| Program | Inputs after executable | Output |
|---|---|---|
| train | none | Symbol and job counts |
| extract | none | Sparse potentially overloaded buckets plus full counts |
| pair | map, optional fresh ledger path | Stable hash versus CPU |
| tier | same as pair | Separate pre-open tier diagnostic |
| candidate | two-map file, optional fresh ledger path | CPU control versus co-burst candidate |
| grid | grid map | Service, worker, target and minute totals |
| windows | none | Selected 5 µs ticks and locate IDs |
| rotate | training day index 0 through 3 | Sparse overloaded groups and per-locate totals and peaks |
| controls | 27-map file | Matched totals and 27 rows in input column order |

All programs except rotate read one complete gzip member on stdin. Use only authorized direct inputs. Treat output as provisional until success, including partial feature streams. Discard no failed attempts. For a market analysis separately bind dates, permissions, input digests, binaries and assignments. These executables alone cannot attest provenance or authorize evaluation.

Use one row per exact right-trimmed symbol. A single map has symbol, tab, and owner 0 or 1. A two-map file adds a tab and second owner. A grid row contains the symbol, tab, then the two-worker owner, four-worker owner and group separated by spaces. Groups 0, 1 and 2 identify targets, additional top-volume symbols and the rest. Include every target when constructing a grid. Unseen symbols fall back to the seeded hash. The paired ledger contains symbol, eligible, intrinsic, first-arm recoverable, second-arm recoverable, common recoverable and censored counts.

Only exact directory repeats preserve state by default. The tier executable additionally permits a pre-open 2 to 1 tier revision with all other directory payload bytes identical. This is an exploratory policy. Signal scoring rejects an early open and clips late closing times to scheduled hours. The grid and pair replay all jobs in wire order.

The packed input to placement.fit uses the upper bits for a dense bucket index and lower 32 bits for a symbol count. Every bucket exceeding 333 jobs at 300 ns must be retained. Provide full counts separately for ordering and tie-breaking. Tests compare assignments against the existing full greedy implementation.

## Refit a development comparison

Use one fresh feature file per authorized training date. Keep dates in ascending order and verify their independent source and stream digests before use. The CLI rejects a repeated local file but cannot authenticate dates or detect renamed copies of its input.

```sh
umask 077
python3 -B research/placement.py "$NEW_MAP" "$FEATURES_A" "$FEATURES_B"
```

The output is a fresh two-map file. The first worker ID is the workload comparator and the second is the co-burst candidate. For the candidate executable, control0 and control1 refer to the comparator loads. candidate0 and candidate1 refer to the candidate loads. The single-map executable instead reports hash0, hash1, cpu0 and cpu1. research/ledger.py validates the single-map result and ledger together.

These are engineering tools for separate explorations. They do not replace earlier pinned executables, authorize new market runs or change study acceptance.

## Fixed-window controls

Windows emits native-endian uint64 records. The low 16 bits hold the locate and the remaining bits count 5 µs ticks across three concatenated five-minute intervals starting at 09:30, noon and 15:55 exchange time. Intervals are left-inclusive. The registry and totals go to stderr. Keep the registry with the same day's records.

Rotate reads these records. Rows contain arm, segment, bucket, locate and count. Arms 0 to 5 use aligned and half-offset buckets at 10, 100 and 1000 µs respectively. Edge fragments stay separate. Arms 6 to 24 rotate aligned 100 µs buckets independently by locate within each segment. The MT19937 initialization uses seed 1729 through 1747, day index and segment. Counts and peaks are checked before filtering. Retain a group only when combined work exceeds its nominal width. A T row gives locate, volume and aligned 100 µs peak. Group rows by day, segment and bucket before packing. Pass the corresponding width in ns to placement.fit.

Controls takes symbol, tab and exactly 27 binary digits per line. The first column is the comparison baseline. The first output row gives frames, jobs, eligible, intrinsic, censored and fallback symbols. Each subsequent row gives recoverable misses, rescues, harms, common recoverable misses and job counts for workers zero and one. Job counts include out-of-hours state. Use separate metadata for the arm order. Replay uses 300 ns per update.
