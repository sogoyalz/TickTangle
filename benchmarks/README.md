# Native order-book timing

Build and run the synthetic calibration from the repository root.

```sh
cmake -S . -B build/release -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/release --target native_timing
build/release/native_timing
```

The executable emits CSV to standard output. Each row reports the working set,
initial live-order count, message mix, timing range, median, and empty-loop
median. The smallest positive step seen across successive steady-clock reads
is recorded as a clock probe. It measures observed clock stepping under this
harness. The empty pass walks the same job array and sums instrument indices.
It is reported separately, without subtracting it from the active timings.

The timed block includes instrument lookup, mutation, and a read of the best
bid and ask after each job. Order generation, book initialization, state checks,
and output happen outside the timed block. Each row excludes one warm-up and
reports nine measured samples. The harness checks a visibility checksum, final
live orders, and price levels on every run, including warm-up.

## Mixed-lifecycle fit

The original homogeneous training blocks accumulated live orders during adds
and removed preloaded orders during deletes. The holdout repeatedly opened and
closed price levels with one transient order at a time. The new training blocks
exercise that same book state and allocation pattern. Training and evaluation
each start with two standing orders per symbol.

For each working set of one or 64 symbols, `train` rows cover all 32 combinations
of low and high shares for `F`, `E`, `C`, `X`, and `U`. Each design runs 2,048
lifecycles at 25% or 75% exposure to each feature. `training_design` is the bit
mask in that feature order, with the least significant bit for `F`. Designs run
in seeded shuffled order. For each feature, the difference in average median
time per lifecycle between high and low designs is divided by their 0.5 share
difference. The fit derives a base lifecycle cost by removing the contribution
of all five features at their average share of 0.5.

Each lifecycle has one `A` or `F` and one `D`. The training variation identifies
the combined costs `A_plus_D_ns` and `F_plus_D_ns`. The other coefficients are
incremental `E`, `C`, `X`, and `U` costs in these mixed blocks. The resulting
model applies to closed synthetic lifecycles with this working set. It does
not provide separate measurements for adds and deletes or for messages in
larger live books.

The original 2,560-job holdout is `M`. The independent `V` holdout changes the
message mix and has 1,980 jobs. The benchmark fits once per working set from the
training medians, then predicts both held-back blocks using their message counts.
The receipt reports absolute relative error against the observed block median
and the unchanged 20% check. A nonpositive estimate or observed duration gives
an `unresolved` row. CTest reconstructs coefficients and predictions from the
training rows and checks the measured status without a wall-time pass requirement.

## Release verification

Twenty paired launches on macOS arm64 with Apple Clang 21 alternated which
executable ran first. The previous executable is the homogeneous model at
commit `103bd42`. The new model passed all 80 held-back checks. Each cell
below reports the median and range of absolute relative error across the
20 runs.

| Symbols | Holdout | Homogeneous fit | Mixed fit |
|---:|---|---:|---:|
| 1 | Original | 37.41% [33.39%, 40.12%] | 2.26% [0.15%, 10.78%] |
| 64 | Original | 21.25% [18.09%, 26.07%] | 2.54% [1.02%, 5.15%] |
| 1 | Alternate | — | 2.42% [0.79%, 13.75%] |
| 64 | Alternate | — | 2.09% [0.55%, 3.08%] |

## Calibration from an ITCH archive

Use a verified development archive and choose the window, maximum job count,
block size, and chronological training split before collecting timings. Record
the archive SHA-256, source date, executable revision, and host alongside the
output. These example window bounds cover 10:00:00 to 10:00:10 ET.

```sh
cmake --build build/release --target native_archive_timing
build/release/native_archive_timing 36000000000000 36010000000000 1000000 1024 \
  < "$development_archive" > "$private_output/timing-blocks.csv"
python3 -B python/analysis/archive_calibration.py "$private_output/timing-blocks.csv" \
  --training-blocks 16 > "$private_output/timing-fit.json"
```

The benchmark reconstructs the window's initial books, validates the whole
archive, and retains at most the requested number of jobs. It times consecutive
blocks against copies of the books touched by each block, starting from their
actual state at the block boundary. It checks final books and the visibility
checksum against serial replay. Setup, I/O, and the empty-loop diagnostic are
outside the active measurement. The CSV includes source ordinals, job mix,
initial order count, and the nine-sample timing range.

The analyzer fits the seven message counts against block medians from the
chronological training prefix, then reports absolute relative errors for every
later block. Rank-deficient or nonpositive training estimates leave the fit
unresolved. The 20% check is descriptive for the selected development window.
Real market timing measurements remain pending access to the development data.
Phase 7 continues to use its frozen assumption of 300 ns per job when fitting
owner maps. [Owner-map workflow](../docs/placement_baselines.md)

### Profiling replay setup across instrument counts

From a Release build, run the synthetic profiler with an optional fourth argument
to vary the number of instruments. The default remains four.

```sh
build/release/replay_profile 262144 1 0 4096
```

Use an even symbol count from 2 through 65,534. The job count must be a
multiple of eight and of twice the symbol count so every order is deleted.
The profiler checks terminal state before emitting JSON. Compare setup_ns,
audit_ns and wall_ns separately. Run the same fixture in alternating order
across builds and retain all trials. Setup includes routing and cloning.
The per-trial route cache allocates a page of 256 entries for each touched
high byte of a stock locate and releases it before dispatch. The reported
lookup_bytes field measures probe selection storage only. Use peak_bytes
for process-wide memory, where supported.
