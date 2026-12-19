# Reproducing the LLVM counter check

Use a fresh Apple Clang coverage build, a separate empty directory for the raw profiles and the normal project Python environment. The executable directory must contain the complete instrumented test build. Leave benchmark exporters and the native probe matrix enabled. The previous audit's project exclusions apply unchanged.

```sh
set -eu
umask 077
b=build/coverage-fresh
out="$PWD/results/coverage-fresh"
mkdir -p results
mkdir "$out" "$out/raw"
cmake -S . -B "$b" -G Ninja -DCMAKE_CXX_COMPILER=/usr/bin/clang++ \
    -DCMAKE_CXX_FLAGS="-Wall -Wextra -Wpedantic -Werror -fprofile-instr-generate -fcoverage-mapping -fprofile-update=atomic" \
    -DPython3_EXECUTABLE="$(command -v python3)"
cmake --build "$b" -j 4
LLVM_PROFILE_FILE="$out/raw/%m-%p.profraw" ctest --test-dir "$b" -j 3 --output-on-failure
python3 -B tools/coverage_review.py "$b" "$out/raw" "$out/check"
python3 -B -m unittest discover -s tools -p test_coverage_review.py
```

Atomic profile updates protect shared instrumentation counters in threaded code. They can alter scheduling. Never use this build for latency conclusions. The profile checker expects LLVM's instrumentation profile text format, JSON coverage mappings and a single-source mapping for each project function. Use matching llvm-cov and llvm-profdata versions for the compiler. The checker uses the tools on PATH or xcrun when absent.

## What is checked

1. Group profiles by module signature and match their emitted function names to the coverage map of exactly one executable. Reject missing, duplicate, ambiguous or unexpected program identities. A module signature does not authenticate a build. Keep the build and collection together.
2. Export each executable with its own merged profile. Any local diagnostic is a failure. Sum counter values by relative filename, mangled function, region or branch, source coordinates and branch outcome.
3. Compare that sum to all programs with one merged profile. Preserve every combined warning. A zero-hash warning is explainable only when the named mapping lacks a local counter, another module emitted the function, the diagnostic inventory matches exactly and all underlying counters agree. Unexplained diagnostics and mismatched values fail the check.
4. Use the full combined LLVM summary for the line and branch denominators. Linked headers and multiple instantiations make sums of per-program totals inappropriate. The missed counter inventory is for test design. It has a different unit from source lines.

A valid review ends with `review.json`. Preserve failed directories and diagnostics. Exact hit frequencies can vary between runs, especially for polling loops. Require exact counter reconciliation within each collection. This checks instrumentation consistency, with no inference about market coverage, untested schedules or absence of data races.

The checker reads the actual counters from llvm-cov export JSON. For the separate diagnostic dump it checks the exit status and stderr messages and discards unused debug stdout. A non-text byte in that stream previously stopped Python before it could check the warning inventory. The regression exercises non-text stdout and verifies that an unexpected diagnostic still fails. Complete JSON output remains strictly decoded.

The separate `llvm-cov report -dump` pass now uses `--num-threads=1`. One automatic-thread dump aborted after the test suite finished. On the same combined profile, 12 subsequent automatic-thread dumps had different stdout digests. Twelve single-thread dumps were identical. All 24 stderr inventories matched. The abort did not recur in that probe, so its precise cause remains unknown. Only this diagnostic pass is serialized. Counter extraction, test instrumentation, coverage exclusions and all underlying evidence remain unchanged. The export and dump must agree on the warning summary before the per-function checks. A failing LLVM process now retains its available stderr alongside failure.txt.
