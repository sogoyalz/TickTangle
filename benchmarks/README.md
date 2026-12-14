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
reports nine measured samples. The harness checks a visibility checksum and
final levels on every run, including warm-up.

Each working set trains per-type costs on homogeneous 512-job blocks. It then
predicts a separate 2,560-job mix by summing the fitted median costs weighted
by its type counts. The holdout uses short add-to-delete lifecycles. Training
and holdout can differ in live-order population even at the same symbol count.
The receipt reports the absolute relative prediction error and the 20% check.
Tests verify counts and prediction arithmetic without a timing pass requirement.

## Local synthetic receipt

A Release run on Darwin arm64 using Apple Clang 21 showed a 41 ns minimum
observed clock step. Both rows used nine samples and an empty-loop median of
2,375 ns for the 2,560-job holdout. Values below are rounded from the CSV.

| Symbols | Active minimum, median, maximum (ns) | Predicted block (ns) | Relative error | Check |
|---:|---:|---:|---:|---|
| 1 | 68,958 / 81,167 / 159,917 | 60,250 | 25.77% | Outside |
| 64 | 78,375 / 79,167 / 81,083 | 72,645 | 8.24% | Within |

These measurements are specific to the synthetic fixtures and the local
machine. Market-data calibration, replay-map sensitivity, and a review of the
research gate require representative initialized feed blocks.
