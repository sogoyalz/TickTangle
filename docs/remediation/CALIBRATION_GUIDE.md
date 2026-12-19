# Calibration procedures

## Private order sensitivity follow-up

The original no-argument lifecycle benchmark still shuffles with seed 1729. Its new `--training-plan` option prints the two design sequences without measuring a block. The separate `--reverse-training` option reverses each training sequence. Both keep the symbol order, mixes, repeated samples, estimator and held-back M then V unchanged. No protocol parameter changes.

Use a fresh private directory and the same release binary throughout. With no other benchmarks running, execute the [order diagnostic](../../tools/SYNTHETIC.md#optional-order-diagnostic). The runner records the executable and code digests and exact schedule before measuring 12 separate processes. In odd pairs original runs first, in even pairs reverse runs first. The attempt pin binds the plan and every launch, including partial output and diagnostic streams. Failed attempts remain in place. The review requires direct, complete files and the expected order for each mix. A failed process, duplicate stream or malformed design withholds the paired summary. A complete measurement can still have a nonpositive fitted cost. Both holdouts for that fit then remain unresolved. All such outcomes stay visible.

Within each pair and symbol count, let i be a design's original zero-based position. Its change in position is 31 − 2i. Subtract its original duration from the reversed duration. The linear slope equals the sum of position changes times duration changes divided by the sum of squared position changes. A constant additive shift across the two launches cancels because the position changes sum to zero. Multiply by 31 to express the estimated difference between the endpoints in ns per block. This calculation does not distinguish nonlinear drift, workload interactions, cache history or scheduling effects. Holdouts occur after training in both orders.

Each cost also has an observed range across 32 fits, each leaving out one training design. This describes sensitivity to a single omission. It is neither a confidence interval nor a replacement for the full fit. Keep the three earlier batches separate. The repeated measures do not identify seven individual lifecycle costs or calibrate the model on market traffic.

## Binding archive timings to development inputs

Use `pilot/archive_blocks.py` for a complete development timing attempt. A CSV on its own can have valid arithmetic and still describe a different service window. The source check streams the selected archive independently, keeping remaining share counts keyed by locate and order reference. It applies the pre-window prefix and counts only the jobs with arrival in [begin, end). For each block it adds the live order count for a locate just before that locate's first job. Updates before that job within the block affect other locates only. It counts the first and last source records, distinct locates and each of A, F, E, C, X, D and U. The last block can be shorter. No row may be omitted or appended. The benchmark separately rebuilds prices and compares each repetition against serial state.

A one-date development inventory or the full pinned inventory is required. Use the [access checklist](NASDAQ_ACCESS_CHECKLIST.md) first. Only the development file named by DAY is opened. A standalone rehearsal accepts generated inventories only. The input pin is SHA-256 of the inventory file's exact bytes. Retain it independently. Record the development date, begin and exclusive end in integer exchange nanoseconds, block length in jobs, number of earlier training blocks, total measured job limit and live order limit before measurement. Select limits according to the available machine and authorized development pilot. The live limit applies to the entire prefix up to the end of the window. Python memory scales with live orders, touched locates and retained block count. It has no calibrated bytes-per-order guarantee. Account separately for the native book, window jobs and file cache.

```sh
umask 077
"$P" -B pilot/archive_blocks.py run "$ATTEMPT" \
  --inventory "$D/inventory.json" --pin "$INVENTORY_PIN" --day "$DAY" \
  --executable "$BUILD/native_archive_timing" --begin "$BEGIN_NS" --end "$END_NS" \
  --block-jobs "$BLOCK_JOBS" --max-jobs "$MAX_JOBS" --max-live "$MAX_LIVE" \
  --training "$TRAINING_BLOCKS"
"$P" -B pilot/archive_blocks.py verify "$ATTEMPT" --pin "$REPORT_PIN"
```

Each attempt needs a fresh folder. Keep both printed digests. REPORT_PIN is the second digest. Offline verification uses the recorded expected blocks, process result and timing CSV with the matching analysis code. It does not reopen the archive. Retain the original source separately under its authorization. The manifest and local digests cannot authenticate the provider, rule out all file changes during execution, or prove that a given program produced the measurements.

A complete attempt can return `outside` or `unresolved`. Review report.json, all held-back errors, the rank, and the original timing range. A failed launch or invalid block inventory prevents a valid fit. Preserve its partial folder and failure record. Do not select new blocks after reading outcomes. These diagnostics never promote a service cost or change the protocol. Synthetic unit checks are available with `ctest --test-dir "$BUILD" -R '^calibration[.]source_blocks$' --output-on-failure`.
