# Phase 6 native development gate

**Decision.** The synthetic correctness gate passed. The market hardware
gate remains closed pending initialized market development windows, a
producer budget derived from their quote lifetimes, and a probe-overhead
comparison. The local timings below describe pacing on synthetic inputs.

## Runs

The December 14, 2026 run used macOS 27.2.1 on arm64. The Release and TSan
builds used Apple Clang 21.0.0. The ASan, UBSan and libFuzzer build used
Homebrew LLVM 23.1.7 with the macOS SDK. Separate builds kept the thread
and address sanitizers apart. The suite counts include the clock probe, ring stress, paced
dispatch and initialized archive replay.

| Build | Result |
|---|---|
| Release | 18/18 CTest checks |
| ASan and UBSan with decoder fuzzing | 20/20 CTest checks |
| TSan | 18/18 CTest checks |
| Python pilot and order-book reference | 16/16 tests |

The Release clock probe saw no backward reads or cross-thread ordering
violations in 4,096 samples. The minimum positive step was 41 ns. The
median and p99 interval between consecutive reads were 42 ns. The widest
cross-thread bracket was 25,833 ns and includes scheduling and handoff.

## Warmed pairs

Each synthetic window starts with populated bid and ask books for four
stocks and carries eight warm-up bursts and 64 measured bursts. Both
placements replay 2,592 jobs at the same intended times, including 2,304
measured jobs. A packs the two busiest stocks on one worker. B splits them.
The aligned window gives all four stocks each burst at the same due time.
The staggered window offsets successive stocks by 50 µs within each
250 µs period. Both placements use two 1,024-slot rings and a 2,592-row
timestamp budget.

Each window ran two unscored warm-up trials, one per placement, followed
by ten measured pairs. A seeded shuffle balanced the five AB and five BA
orders per window. Every trial cloned the same starting books and was
checked against a serial replay of that window. All 44 Release trials
completed every job and matched the serial orders, bids, and asks. The
CSV retains every trial, including pair zero for the warm-ups.
[Release run log](native_development_pairs.csv)

The table gives the median within-pair B minus A difference and the range
across the ten pairs per window. Values are exploratory trial p99s in µs.

| Window | Dispatch lag difference, median [min, max] | Due-to-finish difference, median [min, max] |
|---|---:|---:|
| Aligned | 0.001 [−1.250, 1.291] | −1.375 [−5.375, 20.458] |
| Staggered | 0.022 [−0.042, 2.708] | 0.042 [−1.750, 2.167] |

The due-to-finish differences changed sign in both windows. The median
per-trial routing bracket was 41 ns in each arm and window, close to the
42 ns consecutive-read interval. These timings do not isolate the cost
of recording timestamps. Both arms used full probes throughout.

The paired executable was also run under each sanitizer build as a
concurrency check while builds and checks shared the host. ASan and UBSan
had 42 complete trials and two ring-full trials. TSan had 43 complete
trials and one ring-full trial. Those three trials all stopped at the first
rejected job and drained their published prefixes. The ASan and UBSan
trials completed 1,252 and 1,929 of their planned 2,592 jobs. The TSan trial
completed 1,731. No sanitizer diagnostics were emitted. The instrumented
timings are outside the Release comparison.

## Reproduce the Release run

```sh
cmake -S . -B build/native-release -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/native-release --target native_development_pairs native_clock_probe
build/native-release/native_clock_probe
build/native-release/native_development_pairs > build/native-release/development-pairs.csv
```

Use a separate Clang build with `-DTICKTANGLE_FUZZ=ON` for ASan, UBSan,
and the fuzz smoke check. Use another Clang build with `-fsanitize=thread`
in both `CMAKE_CXX_FLAGS` and `CMAKE_EXE_LINKER_FLAGS` for TSan. Run CTest
in each build directory. The placement tests require a Python interpreter
with NumPy available.

### Check a development run before comparison

Keep the entire output, including warm-ups and invalid trials. Use a new output filename on each launch. After the exporter exits successfully run `python3 -B tools/qualify_pairs.py path/to/trials.csv`. A nonzero result withholds the comparison. Passing checks the fixed 44-row design and timing fields. It does not establish CPU exclusivity, acceptable probe bias or portable latency.
