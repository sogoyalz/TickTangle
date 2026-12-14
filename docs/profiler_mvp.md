# TickTangle profiler MVP

The `profiler-mvp-v1` checkpoint freezes the synthetic profiler and
[receipt schema v5](replay_receipt.md). The receipt records the input hash,
worker assignment, shared and isolated timings, quote deadlines, outcomes,
and busy-period evidence for the first eight misses of each class. Every
distinct rival in a sampled busy period gets its own removal replay.

## Audit

F1–F8 and F15 use the invented microsecond ledger, converted to integer
nanoseconds at the test boundary. F5 also checks the alternate invented
wire order.

| Examples | Verified behavior | Evidence |
|---|---|---|
| F1–F8 and F15 | Exact shared and isolated finishes, deadline outcomes, and residual work | [Native ledger audit](../tests/unit/profiler_examples_test.cpp) |
| F3 and F15 | Both solo removals can rescue the same quote, or both can fail at the tighter deadline while full isolation succeeds | [Rival-removal tests](../tests/unit/busy_period_test.cpp) |
| F9, F11, F13, F16 | Timestamp collapse, last-job barriers, halt and resume, missing sides, locked books, session censoring, and price-only handling of size changes | [Quote lifetime tests](../tests/unit/quote_lifetimes_test.cpp) |
| F12, archive part | Truncated frames and invalid archives are rejected | [Frame tests](../tests/unit/framing_test.cpp), [gzip tests](../tests/unit/gzip_archive_test.cpp) |
| F14, archive clock policy | An inversion rejects the archive replay | [Archive tests](../tests/integration/archive_quote_lifetimes_test.cpp) |
| Full replay | Exact receipt, repeat-run digest, intrinsic and recoverable cases, and rejection with no receipt | [Receipt integration test](../tests/integration/check_replay_receipt.py) |

Native ring capacity checks (F10), packet sequence gaps (F12), a clamped-clock
diagnostic (F14), and size-sensitive labels (F16) are outside this checkpoint.

## Reproduce the smoke demo

Run from the repository root. The fixture generator uses invented orders and
requires no external data.

```sh
cmake --preset dev
cmake --build --preset dev
ctest --preset dev --output-on-failure

demo_dir=$(mktemp -d)
python3 -B tests/integration/replay_fixture.py "$demo_dir/session.gz" --case rival
for variant in first repeat; do
  python3 -B python/analysis/replay_receipt.py build/dev/replay_rows \
    "$demo_dir/session.gz" --cost-ns 1 --workers 1 > "$demo_dir/$variant.tsv"
done
cmp "$demo_dir/first.tsv" "$demo_dir/repeat.tsv"
python3 -B python/analysis/replay_receipt.py build/dev/replay_rows \
  "$demo_dir/session.gz" --cost-ns 1 --workers 2 > "$demo_dir/dedicated.tsv"
awk -F '\t' '$1 ~ /^(score|busy|ahead|remove|receipt_sha256)$/' "$demo_dir/first.tsv"
awk -F '\t' '$1 == "score"' "$demo_dir/dedicated.tsv"
```

With one worker, the quote at ordinal 10 finishes at its 7 ns deadline. The
isolated finish is 6 ns. Removing stock locate 2 recovers the quote, even
though its job has already completed by the barrier's arrival. The job's
effect passes through earlier work for the target stock. With two workers,
the same quote finishes at 6 ns and is on time. For the intrinsic fixture,
generate `--case intrinsic` at a fresh path. The isolated and shared finishes
both equal its 6 ns deadline.

This checkpoint demonstrates a fixed-cost, single-session FIFO model using
exchange timestamps and synthetic workloads. Real-feed validation, market
service calibration, and placement comparisons remain open. Individual rival
removal outcomes can overlap and are reported separately.
