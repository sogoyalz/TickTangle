# Native replay window and clock probe

`prepare_native_replay_window` consumes a validated gzip archive in wire
order. It reconstructs all displayed orders before the warm-up boundary
and copies those books for trial initialization. Directory entries that
arrive later in the retained interval have empty starting books. The
retained jobs carry predecoded order deltas, source ordinal, fixed worker,
and intended nanosecond offset from the first retained job. Equal offsets
retain wire order.

The caller supplies warm-up start, the half-open measurement interval,
an owner map, a model service cost, and a job limit. The function retains
only jobs in the warm-up and measurement intervals. It still validates
the complete archive and book transitions before returning. A missing
owner, empty measurement, or exceeded job limit fails preparation.

The queue diagnostic compares modeled work remaining at the measurement
boundary from the complete session prefix and from a cold queue started
at the chosen warm-up boundary. A difference means the warm-up would
lose backlog in that model. Use a longer prefix and compare again. An
exact match is evidence for the supplied modeled cost. Physical queue
convergence requires paced worker measurements.

The synthetic archive fixture checks an exact book copy, tied release
offsets, owner routing, the exclusive end boundary, and final orders and
levels against replay initialized before the first order. The short
warm-up leaves 4 ns instead of 12 ns of modeled carry on the busy worker.
The extended warm-up reproduces full-prefix carry on both workers.
[Window integration fixture](../tests/integration/archive_quote_lifetimes_test.cpp)

## Run the clock probe

```sh
cmake --preset dev
cmake --build --preset dev
build/dev/native_clock_probe
ctest --preset dev -R 'replay.clock_probe|orderbook.archive_quote_lifetimes'
```

The probe reports the smallest observed positive step, median and p99
interval between consecutive reads, and cross-thread bracket checks.
A synchronized handoff places the worker read between two calling-thread
reads. Bracket width includes synchronization and scheduling time.
A nonzero exit means the probe observed a backwards reading, a
cross-thread ordering violation, or no positive step.

One local development run gave a 41 ns minimum observed step, a 41 ns
median and 42 ns p99 consecutive-read interval, with zero backward
reads and zero cross-thread violations in 4,096 samples. These values
are local observations.

## Worker ring

`SpscRing` holds indexes into the prepared window's immutable job array.
Each worker gets a ring with a fixed, positive power-of-two capacity. The
dispatcher publishes indexes and the worker copies them before releasing
the slots. The two progress counters use separate 128-byte alignment.

`try_push` returns false on full and preserves the published prefix. The
dispatch loop must stop dispatching, mark the trial invalid, and let the
worker drain that prefix. `try_pop` returns false on empty and leaves its
output alone. The ring tests cover both boundaries, repeated storage
wraparound, and ordered transfer between threads at capacities 1, 2,
and 64.

```sh
ctest --preset dev -R replay.spsc_ring
```
