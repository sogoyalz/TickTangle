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

Market calibration still needs representative initialized feed blocks. The
Phase 7 protocol continues to use its assumed 300 ns per job.
