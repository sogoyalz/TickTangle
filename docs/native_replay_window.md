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
owner, empty measurement, or exceeded job limit fails preparation. The
archive must contain both regular-market boundary events (`S/Q` and `S/M`),
even when the retained window ends before the market closes.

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
dispatch loop stops dispatching and lets the workers drain that prefix.
`try_pop` returns false on empty and leaves its output alone. The ring tests
cover both boundaries, repeated storage wraparound, and ordered transfer
between threads at capacities 1, 2, and 64.

```sh
ctest --preset dev -R replay.spsc_ring
```

## Paced dispatch

Pass an initialized window and the per-worker ring capacity to
`run_paced_replay` in `ticktangle/paced_replay.hpp`. The optional third
argument limits the total timestamp rows, including warm-up jobs, and
defaults to 1,000,000. Storage is allocated before pacing, with at most
one row per planned job. If the next job has no row, dispatch stops before
attempting it. A zero-row budget finishes with no jobs published.

The replay clones the initial books, assigns each book a single writer,
and waits for the worker threads
to be ready before choosing a common steady-clock origin. The caller
dispatches in feed order at the original 1× offsets. Long waits sleep and
the last 50 µs use clock polling. Overdue jobs go out immediately and
every later job keeps its original deadline.

The result returns the drained books and timing rows indexed by job, including
warm-up jobs. Each row records the due offset, actual dispatch attempt,
pre-publication time, and worker start and finish. Dispatch lag is
`attempt_ns - due_ns`. The interval from pre-publication to worker start
includes publication overhead. Check `valid()` before using a trial.
The result includes planned, published, and completed job counts, and an
invalid result carries a failure reason and a job index when available.
Ring or timestamp exhaustion stops dispatch and drains the published
prefix. A full ring includes the rejected attempt in the timing rows and
sets `first_full_job`. A full timestamp log identifies the first unlogged
job in `failure.job_index`.

When a worker throws, its queue stops processing and the other workers
drain their published jobs. The result retains the attempt timings and
the original exception in `failure.worker_error`. Invalid setup still
throws. The post-run audit also flags missing completion records and
invalid timestamp ordering.

The synthetic tests force late dispatch and a full ring with a controlled
clock, inject missing and backwards timestamps, and check prefix drain and
worker failure with live threads.
The archive test compares final orders and price levels against serial
replay. These checks establish the dispatch contract. Native miss scoring
and a hardware pacing budget still require validation.

```sh
ctest --preset dev -R 'replay.paced_dispatch|orderbook.archive_quote_lifetimes'
```

The [native development gate](native_development_gate.md) records the
sanitizer runs, warmed synthetic pairs, and the market hardware decision.
