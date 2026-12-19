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

## Compare physical warm-up lengths

The optional `--prefix` mode in `native_probe_matrix` runs both histories on actual threads. It is separate from the original capacity matrix. Use the [generated runner](../tools/WORKSPACE.md#compare-worker-history) to generate and check these trials. It takes no archive argument.

The measurement interval starts at 8 ms and ends just before 24 ms. Both histories reconstruct book state from the beginning of the same synthetic session. The 2 ms history dispatches 672 earlier jobs. The 4 ms history dispatches 1,344. Both then dispatch the same 5,376 jobs at 1×. Each placement has two workers. Each worker uses a ring with 8,192 slots. Each trial uses full timestamp collection and book updates. Before any worker trial the native program checks both serial boundary states and both serial terminal states against a common reference. It compares all live orders and levels. After each run it checks the observed terminal books against the reference. The trial boundary state on the worker is inferred from the timing records. There is no pause or book snapshot at that instant.

The model independently carries the FIFO clocks from the full prefix and from each warm-up start at 300 ns per job. The native runner rejects model disagreement. The Python verifier recomputes both clocks from the wire. The measured test asks whether **all** prior jobs finished by the intended measurement start. It counts overdue work even if the dispatch thread has yet to attempt it. This count includes service in progress and producer delay. It cannot be interpreted as the number of entries physically waiting inside an SPSC ring.

For boundary B, worker finishes F and measured clock band e, count finishes strictly greater than B + e, B and B − e. These give minimum, observed and maximum counts under the indicated perturbation. A finish equal to B is complete. Clearance is B minus the last earlier job's finish. Positive means spare time. Negative means work carried over. The band uses the larger of the observed minimum clock step and p99 consecutive-read interval. It is a sensitivity check and cannot bound scheduler or instrumentation effects.

A clear pair requires both workers to have zero maximum unfinished jobs at both lengths. A trial is busy if any worker has a positive minimum. Otherwise a nonzero maximum leaves it near the boundary. A failed trial withholds its worker results. Pair zero runs both histories and both placements for startup and is outside the ten scored pairs. In each placement five pairs start short and five start long. Placement order alternates. This test does not certify that a different history would also clear. If a measured boundary is sensitive to history, investigate a longer prefix or an idle point before drawing any inference. Retain every original attempt.
