# Reproducing the synthetic studies

Run from the project root in the Python environment used for CTest. These commands assume an existing Release build and a new output directory on every invocation. The generated sources have no relationship to real events on the nominal calendar dates. Keep outputs private.

```sh
umask 077
mkdir -p results
python3 -B pilot/skew.py
python3 -B tools/synthetic_rehearsal.py build/release/replay_rows results/synthetic-check
python3 -B tools/source_copy.py results/source-check
```

The first command after setup compares uniform, heavy, aligned and disjoint workloads at identical total cost. In the aligned case each worker has waits 0, 1, 2, 3 per period. Staggering its two instruments gives 0, 1, 0, 1. The heavy case carries work across the boundary. These constructed maxima show the mechanisms and say nothing about the frequency of real tail events. The F14 prefix check in the pilot only diagnoses backward times and ties. It never repairs the exchange clock used for scoring.

The study rehearsal runs training, evaluation, verification and rendering twice. A successful run leaves a file inventory in verified.json. Repeatability applies to the same interpreter, platform, sources and binary. At finalization the runner checks the code and executable again. A changed configuration invalidates that run. Retain failed directories.

The copy tool exports only [listed files](../tools/synthetic-files.txt). It rejects indirect paths and selected local content markers. It does not perform a license or disclosure review. Keep its printed digest independently. Compare two exports with `diff -qr` and check the manifest pin before using the copy. Follow its [standalone instructions](../tools/SYNTHETIC.md) in a private directory outside any checkout, with no market data mounted. The copy allows only synthetic study inventories. A base commit identifies the original revision, while the inventory binds the working files. No publishing step is included.

## Native development measurements

```sh
python3 -B tools/host_preflight.py results/host.json
python3 -B python/analysis/native_experiment.py build/release results/probe-check
```

The preflight records topology information where available. It never certifies exclusive use or grants counter permission. The generated replay has two placements and four instruments. A packs the two busiest instruments, B splits them. Both use the same input, two workers, a 2 ms history ahead of a 16 ms measurement and serial book checks. A second 4 ms prefix must show modeled backlog convergence and identical starting books. This does not prove physical steady state.

For each schedule the runner uses one unscored pair per setting and ten scored pairs. A seeded order balances AB and BA. The three probe modes are off, every sixteenth source ordinal, and full. Probe-off has no per-job timestamps. Real mutations and a null consumer each run paced and unpaced. Unpaced capacity includes warmup and drain. Null work must leave books unchanged. Any incomplete arm prevents qualification. Only full, paced, mutating trials join eligible barriers by source ordinal to intended successor times. Equality is expired. The assumed 300 ns model remains separate. An upper bound on waiting includes publication overhead. Clock ambiguity is reported without correction.

Check launches.jsonl even on exit zero. Withheld means the experiment ran and failed a measurement gate. Infrastructure failures return a nonzero exit. The predeclared synthetic gates require no more than 5% absolute change in median capacity for sampled and full probes against off, and a worst observed paced p99 issue lag below 10% of the 250 µs synthetic lifetime. The lag statistic is a diagnostic only. Do not pool repeats as independent sessions, select a passing subset, or infer transfer. Timings may differ between runs.

## Before any controlled Linux run

1. Obtain allocation, permission for any data movement, and a recorded counter policy. Use the host receipt and compare it against the scheduler allocation. Inspect `lscpu -e=CPU,CORE,SOCKET,NODE,ONLINE` and available governors. Reserve distinct physical cores on one node. Account for siblings, competing tasks and memory placement.
2. Record compiler and binary digests, operating system, power and thermal conditions, scheduling interruptions and the process mask. Check per-thread CPU residency independently. A process mask alone cannot guarantee worker placement. The portable development runner does not set worker affinity.
3. Before opening any evaluation window, freeze the permitted windows, paired order, input identity, worker placement, validity thresholds and complete failure ledger. Require initialized prefixes, timing coverage, equal serial state, clock checks, measurement gates, and an independently reviewed exclusion record. Keep unpaced capacity separate from deadline outcomes.
4. If access or isolation is uncertain, keep the work at development scope. Do not run a transfer experiment. See the [hardware guide](design/13_HARDWARE_GUIDE.md) and [replay contract](design/09_REPLAY_AND_CONCURRENCY.md).

## Reading the study output

After a successful rehearsal, open `results/synthetic-check/1/tables/REPORT.md`. It is generated from the same verified evaluation as the plots. The report distinguishes the equally weighted daily mean from the pooled rate and identifies overload settings. It gives the three daily observations, the instrument safeguard and the available block-omission ranges. The instrument table marks absent symbols separately from present symbols with no eligible versions. Timing tables separate all jobs from scored barriers. Blank tail cells are withheld. The nested workload table keeps the target population fixed.

The [linked check](../tools/SYNTHETIC.md#linked-receipt-verification) reconstructs training assignments and each paired cell from the pinned receipts, without calling the native executable or opening archives. It checks the fitted top 100, fixed owner assignments and every nested population. Standalone evaluation verification checks both service arms, the unchanged directory ledger, cost-invariant assignments, timing and the target-only and full populations. Only a structural check of the intermediate workload is possible without the training pin and directory. The command prints a warning in this case. Keep the two pins independently. Local hashes cannot establish who supplied a source or when development choices were frozen.

The reporting checks reconstruct wider blocks and strata from one-minute cells, including negative synthetic offsets. Wait and latency ranks differ by exactly the service cost, with the same eligible tail support. Identical one-worker queues must agree. Increasing a fixed cost cannot make an earlier completion or decrease the total number expired on the same queue. Recoverable misses may decrease as an expiration becomes intrinsic. Every valid setting must reconcile to the same exposure. The renderer also recomputes all summaries. A report is complete only with its final `report_manifest.json`. It binds the source evaluation, reporting code and output digests. Keep all outputs private. A synthetic rehearsal never establishes a market effect.

A completed evaluation with failed dates exits nonzero and retains its manifest. To inspect the failure, use its actual output directory and independently retained pin in a new destination. A configuration change or inconsistent input blocks this diagnostic too.

```sh
python3 -B python/analysis/study.py diagnose results/failed-attempts --frozen "$FAILED_RUN" --pin "$FAILED_PIN"
```

The diagnostic contains the status and reason for every date and setting, plus descriptive counts for surviving comparisons. It generates no pooled or three-day effects, figures or decision. If the evaluation failed before recording a manifest, preserve the partial directory and log as an infrastructure failure.

## Development session sizing

After the synthetic rehearsal, run the following from the repository root. It reads the selected development archive only. Use a fresh output path for each attempt.

```sh
umask 077
python3 -B python/analysis/study_capacity.py results/sizing-example \
  --executable build/release/replay_rows \
  --inventory results/synthetic-check/data/inventory.json \
  --day 2025-12-08 --runs 2
```

The tool checks both source digests and the decoded frame count. It runs one two-worker, 300 ns directory replay, validates its receipt and exercises the timing sorts. It fits no map. A complete sizing run writes a private `development.tsv` and `capacity.json`. Its printed digest binds the capacity record. An invalid input or infrastructure failure returns a nonzero status and retains the reason when the output directory is writable. Preserve interrupted directories even if no report was finalized.

Keep the printed digest independently as SIZING_PIN. Repeat the measurement command with the same options and the additional flag below. The verification command reads the existing folder without modifying it.

```sh
python3 -B python/analysis/study_capacity.py results/sizing-example \
  --executable build/release/replay_rows \
  --inventory results/synthetic-check/data/inventory.json \
  --day 2025-12-08 --runs 2 --verify-pin "$SIZING_PIN"
```

The verifier checks the original inventory bytes and selected source, configuration, executable, receipt and storage formulas. It regenerates the receipt into a digest and compares the bytes by SHA-256. Historical timings, memory peaks and free space remain observations protected by the saved pin. A later run cannot reproduce those values. Use the same build, source files and environment. Older reports lack the new fields. Keep them as historical records and measure in a new directory. Never edit or re-sign an old report.

#### Storage assumptions

Use `volume_scenarios`. The original `scenarios` field remains for compatibility and omits native storage. The new calculation groups output, Python temporary files, native temporary files and the SQLite directory hint by filesystem device. It samples free space once per device. Verify directory choices and permissions first. SQLite can select a fallback. Distinct devices may share an underlying pool or quota. A nonnegative balance alone cannot clear a storage gate.

The measured receipt has size R. Let B be the logical SQLite size from page count and page size. Native scratch N includes one binary row per job plus every full version block and its link. The ABI sizes, block length and scratch location come from `replay_rows --scratch-layout`. Each instrument keeps its own partial tail in memory. Overwriting an earlier link adds no bytes. These are logical file lengths. Filesystem allocation, sort spill, SQLite journals, extra maps and reports need separate headroom.

|Stage|Output|Python temp|Native temp|SQLite hint|
|---|---:|---:|---:|---:|
|Retained across sequential runs|64 × runs × R|0|0|0|
|Replay of second arm|0|R|N|B|
|Paired join|0|0|0|2B|

For each device sum the roles in each row, then add the retained amount to the larger temporary row. Multiply by 1, 2 or 4 and add the requested reserve once per device. The model assumes inputs already reside on disk. There is no allocation or automatic authorization. If any role moves, measure again before making a storage decision.

#### Planning across development sessions

The built-in multiples are illustrations. None is a bound. For a proposed workload, use [the storage planner](../pilot/storage_plan.py) in a fresh folder on the intended output device with the intended temporary directories already set. Set MULTIPLE to a positive integer and RESERVE to a nonnegative byte count. Use the original pin, source tree, inventory and executable for every sample. Set the sample day explicitly.

```sh
python3 -B pilot/storage_plan.py results/planned-storage \
  --executable build/release/replay_rows \
  --inventory results/synthetic-check/data/inventory.json \
  --sample 2025-12-08 results/sizing-example "$SIZING_PIN" \
  --runs 2 --multiplier "$MULTIPLE" --reserve-bytes "$RESERVE"
```

Append another `--sample DAY FOLDER PIN` for each additional distinct development date. Multi-day planning requires samples made with the same complete inventory. The planner opens only the named development archives. It replays each one and records each verification result. A failed sample withholds the entire projection. The command records failures in storage.json and returns 1 for an invalid or incomplete plan. A valid projection with a deficit returns 2. Review the record in both cases. Retain every run and its pin.

Each component uses the largest observed value across the supplied samples, even when different components peak on different days. The multiplier scales the components together. The planner samples free space again and reports unused development dates. For each device it subtracts the reserve and divides by the projected one-multiple cost, rounding down and clipping at zero. The minimum across devices is the number of whole multiples covered by the model. Devices tied at that integer are listed together. Check for shared pools and spill separately. A new projection can differ as disk usage changes. Results are planning information only.

#### Time assumptions

The generation estimate covers eight source inspections and final archive digests, 64 replays, 64 receipt validations, 64 receipt file hashes and 56 timing summaries per run. `linked_review_projection_ns` adds the projected receipt work of the documented sequence. Verification of development and the check before evaluation each rebuild seven receipts. Evaluation also checks the seven development files against the lock. Linked verification and linked rendering each rebuild 64 receipts. That adds 142 validations, 149 whole-file hashes and 116 timing summaries per run. `linked_sequence_projection_ns` includes both generation and review. The separate sample and its verification are preparation costs.

Map fitting, joins, diagnostics, rendering and independent reproduction need additional time. Python and child memory peaks are separate high-water observations. They may occur at different times. A startup sample is insufficient to size production workloads.

### How validation is reused

Within a run, a validated directory supplies the symbol set, job counts and session identity. Training and map resolution reuse this metadata. Every replayed arm still receives its own full FIFO and quote checks. Both the trailing receipt digest and the SHA-256 of the whole file are verified. At finalization the runner compares retained file hashes to the values recorded at validation or serialization. A mismatch invalidates the attempt. Before a successful freeze or evaluation, the CLI also checks the inventory bytes and hashes each archive consumed by that phase again. A freeze never opens an evaluation archive. There is no persistent validation cache. Independent commands still read their inputs from disk.

The timing reader obtains all supported nearest ranks in one ordered query per population using SQLite window functions. The validated fixed service cost shifts each wait quantile to its latency quantile. For variable costs it orders latency separately. When a shared worker finishes exactly at a new arrival, the new job begins a fresh busy period. Tail qualification remains unchanged.

## Two-day development pilot

The [pilot specification](design/05_PHASE_ZERO.md) asks how frequently queueing behind other symbols can make a quote expire. Use this separate rehearsal to check the arithmetic and storage layout on two generated sessions.

```sh
umask 077
mkdir -p results
python3 -B pilot/rehearse_traffic.py build/release/replay_rows results/traffic-example
```

Keep the four printed digests separately. The first two identify development sizing records, the third pins the first day's fit and the fourth pins the comparison. Open `first/decision.md` under the new folder. The exposure is deliberately too small to qualify. The repeated comparison must match byte for byte in the same environment. Independent sizing includes host timings and free space, so its digest and downstream manifest pins may differ between launches.

For separate invocations, use the same build, environment and revision for both dates. Use fresh directories, retain failed attempts, and check exit status before accepting any pin. For the example set S1 and S2 to `results/traffic-example/training/sample` and `results/traffic-example/comparison/sample`. Set PIN1 and PIN2 from the training and comparison lines. In a real development run, finish the freeze and retain its pin before preparing the second sample.

```sh
set -e
umask 077
pilot() { python3 -B pilot/development.py "$@"; }
FROZEN=$(pilot freeze results/pilot-freeze --sample "$S1" --pin "$PIN1")
pilot verify results/pilot-freeze --pin "$FROZEN" \
    --sample "$S1" --sample-pin "$PIN1"
REPORT=$(pilot compare results/pilot-compare --sample "$S2" --pin "$PIN2" \
    --frozen results/pilot-freeze --freeze-pin "$FROZEN" \
    --training "$S1" --training-pin "$PIN1")
pilot verify results/pilot-compare --pin "$REPORT" \
    --sample "$S2" --sample-pin "$PIN2" \
    --frozen results/pilot-freeze --freeze-pin "$FROZEN" \
    --training "$S1" --training-pin "$PIN1"
```

Version 2 pilot manifests include the first session's totals in the comparison. Preserve previous records with their original source snapshots. Generate new records in fresh folders when upgrading. The reduced study and its protocol retain their own version numbers.

The comparison verifies the training manifest and reconstructs the first day from the independently pinned sizing folder before opening the second sample. Linked verification repeats this reconstruction, checks the stored training totals, then recreates the second session. It uses scalar FIFO clocks in wire order, a SQL window over distinct same-symbol timestamps, and the remaining worker backlog at each boundary. It compares the regenerated files by SHA-256. The two implementations share the decoder, owner resolver, scoring and reporting code. This check cannot detect every common implementation error. The separate sizing verification is still necessary to compare a receipt with its original archive.

With only a manifest pin, verify checks the local ledger, paired counts, worker balances and the mechanical decision using the included first-day totals. It prints a warning. It cannot establish which jobs were omitted, reproduce training provenance, verify every reported rank or confirm mapped ownership. Use the complete commands above for review.

December 8 trains the count and individual-peak assignments on all supported jobs. Stable hash uses seed 1729. Peak packing uses 100 µs buckets. December 9 reuses the assignments and applies the same stable hash to previously unseen names. A new daily locate does not change an instrument's identity. The pilot rejects reused source IDs, repeated archives and repeated projected streams. These checks can detect inconsistent local records. They do not authenticate the provider.

Each session starts at initialization. Every job competes on its assigned worker. The pilot selects target arrivals in three five-minute windows starting at 10:00, 12:00 and 15:30 ET. The start is inclusive and the end is exclusive. Later jobs outside a window can still set deadlines. An update counts as a candidate only if a later same-symbol job exists, shared service ends at or after that next strictly later arrival, and shared service finishes later than isolation. A candidate need not change a price.

* `summary.csv` gives all three maps at one, two and four workers and five fixed costs. The first day is in sample. For each cell the number expired equals intrinsic plus recoverable. Rescues minus harms equals the decrease in recoverable expirations from hash. Offered load uses the busiest worker's assigned work divided by window duration. The model has integer exchange times and rejects clock inversions.
* `paired.csv` contains 90 rows per day covering all three windows, three worker counts, five costs and two alternatives to hash. Net equals rescues minus harms. Positive net means fewer recoverable misses than hash. Delay and lost useful lifetime differences are alternative minus hash in total nanoseconds, so negative is better. Zero exposure leaves the rate blank.
* `utilization.csv` contains 315 worker rows per day, including idle workers. Each cut counts completions through that instant and excludes arrivals at the cut. Within a window, arrivals count from the left edge inclusive to the right edge exclusive. Completions exclude the left edge and include the right. Pending counts include any job in service. Pending at start plus arrivals equals completions plus pending at end. Remaining service at start plus offered work equals busy time plus remaining service at end. Busy time is the intersection of worker service intervals with the window. Utilization divides this by the window length. Offered load divides the service demand of arriving jobs by the same duration and can exceed one.
* `versions.csv.gz` contains the three finishes together, once per version, cost and worker count. Blank deadlines are censored. `lifetimes.csv` counts each eligible version once, regardless of map or setting. Divide cumulative count by eligible count for the empirical distribution. Added delay is shared finish minus own finish. Nearest-rank tails require at least 100 higher ranks and two quote episodes. Empty cells have no rates. Missing targets appear in `session.json`.
* `buckets.csv.gz` stores nonempty buckets inside the windows. Index zero starts at 09:30 ET. The full-session demand summaries use occupied buckets. Work in the bucket file and the per-worker peak sums in `headroom.csv` assume 300 ns. Sums of individual peaks need not occur together.
* The occupancy heatmap uses the first day's ten most frequently active instruments. At both bucket widths, the high threshold is the lowest count among the top one percent of occupied first-day buckets rounded up, including ties. The overlap file compares target high buckets containing another high name against 19 deterministic per-symbol circular rotations within each window. These controls do not alter queue inputs. They are descriptive only.
* `witnesses.json` retains up to ten two-worker hash examples per cost per day. A separate scalar replay checks their shared and own finishes from the last idle point. The mechanical floor in `screen.json` cannot sign a gate, select a cost, or authorize an evaluation. Check the [decision table](design/05_PHASE_ZERO.md) and inspect individual witnesses before any decision.

* `removals.csv` records one counterfactual per selected competitor in each two-worker hash witness. Rank competitors by descending job count in the busy period, then by symbol. Check up to ten and report both the total and selected counts. The replay drops that competitor's jobs from the entire period while preserving the order and timestamps of every other job. A finish equal to the deadline still expires. A witness can have several individually sufficient removals or none. Do not add the saved times or count intervention rows as separate missed quotes.

The generated example's first AAPL witness has three 300 ns rival jobs arriving one nanosecond before the window opens. They occupy 899 ns after the cut. AAPL finishes at 1,199 ns relative to the cut with the rival, and at 300 ns without it. Its deadline is 400 ns. These are fixed model costs on generated traffic.

The sizing estimate for the reduced study excludes the pilot's sparse buckets, delay sort and indexes. Plan additional scratch space for those, 45 delay observations per eligible target version, and one temporarily rebuilt set of pilot files during linked verification. Set TMPDIR and SQLITE_TMPDIR to approved private storage before starting. This pilot consumes complete validated receipts. It does not establish a full-day resource bound. Keep all outputs private.

## Rechecking native timing uncertainty

Use the existing native launch directories without modifying them. Record each report's SHA-256 at the time of the run and keep it separately. A hash first taken later can detect future changes only. The review requires the matching runner version and generated workload. It checks the plan, reference receipt, clock and timing files, replays the complete trial parser and compares the regenerated gates and transitions with the pinned report.

```sh
umask 077
python3 -B pilot/clock_review.py results/probe-check/aligned results/check-aligned --pin "$ALIGNED_PIN"
python3 -B pilot/clock_review.py results/probe-check/staggered results/check-staggered --pin "$STAGGERED_PIN"
```

Each triple in `bands.json` gives minimum, observed and maximum counts. Let ε be the larger of the minimum positive timer step and p99 read-pair duration. Hold the intended deadline fixed and allow each measured completion to move independently by up to ε. A finish at least ε late always expires, since an exact tie expires. A finish exactly ε early can expire. The inclusive near-deadline count therefore differs from the number of ambiguous classifications. A rescue is certain when A always expires and B can never expire. A rescue is possible when A can expire and B can finish on time. Reverse the arms for harms. Net limits use the smallest A expiry count minus the largest B count, and conversely.

These deterministic bounds describe clock sensitivity. They do not estimate session variability or repair observer overhead. Probe-off, null, sampled, unpaced and warmup trials do not produce paired expiry estimates. Invalid comparisons retain both statuses. A failed timing gate stays failed. Never reinterpret a measured difference between two runs as isolation-recoverable expiration in the FIFO model.

## Checking the full comparison

The larger rehearsal has a fixed mathematical reference. Use the same interpreter and Release build as above. Every destination must be new.

```sh
umask 077
mkdir -p results
python3 -B pilot/study_stress.py build/release/replay_rows results/wide-one
python3 -B pilot/study_stress.py build/release/replay_rows results/wide-two
diff -qr results/wide-one results/wide-two
```

Five generated sessions give 104 symbols equal total work. CPU packing assigns them in sorted order, cycling through worker IDs. The next three sessions reverse the directory and add an unseen rival. The frozen names and the fallback hash determine the owners. The target changes its bid twice in each burst. One rival arrives first at exactly the same time. Every burst starts idle, so the first target change finishes after one service cost if the workers differ and two costs if they coincide. Finishing at the next change counts as expired. The second change can inherit a delay. Each block ends its episode with a censored change.

The check derives the expected rescues, harms, intrinsic misses, extra delay, lost time and useful lifetime from those facts. It checks the early, middle and late subtotals, leave-one-block ranges, equal-day and pooled rates, frozen training rank, nested competitors and supported timing percentiles. The artificial calendar deliberately contains an adverse day. The practical rule must fail even with a positive average and enough exposure to evaluate the instrument safeguard. These outcomes demonstrate the decision logic only.

Inspect `verified.json` and `tables/REPORT.md`. A successful run binds the generator, inventory, freeze, evaluation and report. A failure retains the partial directory and a reason when writable. Repeat comparisons require the same executable and environment. For a new build, compare the numerical tables and generated inputs separately from the binary and environment pins.

## Checking the initialized archive reader

```sh
umask 077
mkdir -p results
python3 -B tests/integration/check_archive_oracle.py build/release/replay_rows \
  --ledger results/archive-seeds.jsonl
```

This separate test uses three generated instruments. Its scan book applies pre-open updates, ties, order changes, halts and auction boundaries. It computes versions from completed episodes and checks the native inventory, job clocks, barrier IDs, censor reasons and scores. Each of 100 seeds includes a corrupted copy after valid updates. Rejection must identify the source record, match the expected error and emit no result rows. The optional ledger records digests and outcomes for each seed. Retain any incomplete file.

With Clang and `-DTICKTANGLE_FUZZ=ON`, CTest also runs the decoder and archive fuzz targets. The archive target rebuilds the gzip envelope around mutated wire records and checks that the streaming and in-memory paths agree on accepted inputs. A finite fuzz campaign cannot prove correctness on all histories.

## Repeat the synthetic native comparison

The optional local repeat takes a complete baseline folder created by native_experiment.py with the default ten pairs. Retain the original SHA-256 values for both report.json files independently. Run on the same build and platform with other project benchmarks stopped. The current preflight remains development-only. No market archive, machine allocation or counter permission is implied.

```sh
umask 077
python3 -B pilot/native_repeat.py launch "$BUILD" "$BASELINE" "$ATTEMPT" --pins "$ALIGNED_PIN" "$STAGGERED_PIN"
```

The first printed digest binds the prelaunch plan, including the two baseline identities, binary and workload assumptions and the fixed wait of 60 seconds. The second binds the resulting attempt. Set ATTEMPT_PIN to that separately saved second digest. Retain the folder on failure. Do not retry to obtain a preferred outcome.

```sh
python3 -B pilot/native_repeat.py review "$BUILD" "$BASELINE" "$ATTEMPT" --attempt-pin "$ATTEMPT_PIN" --output "$APPENDIX"
python3 -B tests/integration/check_native_repeat.py "$BUILD" "$BASELINE" "$ATTEMPT" "$ATTEMPT_PIN" "$APPENDIX"
```

The review reconstructs the gates from raw clocks and timing rows, requires identical input plans and trial order, and rejects copied timing files. Each appendix covers both schedules, both launches, both placements and both consumers. Failure to meet a measurement gate is retained as a result. Missing valid launch evidence prevents a comparison. The elapsed interval measures how long the runner waited. It does not measure CPU temperature, background load or exclusive physical core use. A repeat of generated work cannot establish market transfer.

For code coverage use the separate [LLVM counter check](coverage_reproduction.md). Coverage instrumentation changes the benchmark environment.

## Automated private reproduction

Use the [clean export procedure](../tools/SYNTHETIC.md#automated-clean-review) with an independently retained script and the digest printed by source_copy.py. All copying, rebuilding and analysis stay local. For example, from the project root after creating the pristine source-check above, use the same Python environment.

```sh
umask 077
python3 -I -B tools/offline_review.py verify results/source-check --pin "$SOURCE_PIN"
python3 -I -B tools/offline_review.py run results/source-check results/review-one --pin "$SOURCE_PIN"
python3 -I -B tools/offline_review.py run results/source-check results/review-two --pin "$SOURCE_PIN"
python3 -I -B tools/offline_review.py compare results/review-one results/review-two --pins "$FIRST_PIN" "$SECOND_PIN"
```

Record the last line of each successful run separately as FIRST_PIN and SECOND_PIN. An incomplete review directory has no success receipt. Keep it for diagnosis. The review excludes private datasets, controlled hardware work and external communication. For the optional [lifecycle order experiment](remediation/CALIBRATION_GUIDE.md#private-order-sensitivity-follow-up) use a separate idle interval.

### Scaling generated bursts

Run the wider study directly to exercise the paired analysis with more eligible versions. Keep each output directory fresh and private.

```sh
umask 077
python3 -B pilot/study_stress.py build/release/replay_rows results/wide-a --period-multiplier 5
python3 -B pilot/study_stress.py build/release/replay_rows results/wide-b --period-multiplier 5
cmp results/wide-a/verified.json results/wide-b/verified.json
diff -qr results/wide-a/tables results/wide-b/tables
```

Integer factors from 1 through 10 multiply each evaluation block's repetition count. Training, worker counts, service costs, three evaluation dates and episode boundaries stay fixed. The reference checks exact paired totals and support for p99. Five repetitions per original period yield 53,982 eligible versions after excluding one terminal change per block. These are still three generated dates. More messages within a burst cannot increase the number of independent sessions or establish historical capacity.

The two generated calendars use a fixed gzip timestamp, compression level and empty filename. Their gzip header uses the neutral operating system value. A change to compressed bytes can still change both archive and receipt hashes even with identical event streams. Check both identities before investigating version differences. Keep the original comparison failure and rerun in fresh folders. Never rewrite provider data or omit a mismatched file from comparison.

## Initialized order-book comparison

P2-T06 asks whether each book transition is correct, including transient changes away from the best prices. Build the test target and run the generated comparison locally.

```sh
cmake --build build/release --target order_book_trace
ctest --test-dir build/release -R '^orderbook\.(reference|archive_oracle|prefix_oracle)$' --output-on-failure
```

The [prefix runner](../pilot/prefix_oracle.py) uses Python integer reads and a [scan of live orders](../python/oracle/order_book.py). The [native trace](../tests/integration/order_book_trace.cpp) uses the C++ frame reader, registry, delta decoder and incremental book. It does not route through the gzip archive or lifetime scorer. Both receive the same complete, uncompressed frames from the start of messages. For each displayed update, the comparison checks source ordinal, locate, type, timestamp, padded directory symbol, every live order and both aggregate price ladders for that instrument. Ties keep source order. The exact bytes and the final frame, update and active instrument counts must agree. A report includes hashes of the whole trace and each instrument's ordered transitions. Temporary trace files may contain raw order data. Use private local temporary storage.

For an already authorized local development archive, preselect a positive frame count N. Use the original pin of a v1 one-date or eight-date inventory. Only the named development file is opened. The following is an engineering diagnostic. No fitting or evaluation takes place.

```sh
umask 077
prefix_check() {
    python3 -B pilot/prefix_oracle.py build/release/order_book_trace "$ARCHIVE" "$ATTEMPT" \
        --day "$DAY" --frames "$N" --inventory "$INVENTORY" --pin "$INVENTORY_PIN" "$@"
}
REPORT_PIN=$(prefix_check) && prefix_check --verify "$REPORT_PIN"
```

Use a fresh private JSON path for ATTEMPT. Retain the printed report digest separately. For an authorized [saved range](../pilot/README.md#verifying-an-authorized-local-range), use the saved compressed body in place of the archive and replace the inventory flags with `--range-record "$RECORD" --pin "$RECORD_PIN" --requested-bytes 4096`. An expanded response also requires the original `--first-sha256 "$FIRST_PIN"` and its exact expanded byte count. Use only the two specified pilot dates for ranges. A small prefix may contain no displayed updates. That attempt cannot establish book agreement. Record the failure and stop at the authorized byte limit.

The runner reads through exactly N complete records and never appends a synthetic close. The caps are 320,000 records and one million cumulative live-order and level entries across all snapshots. They bound this exhaustive diagnostic. Requesting too many frames, exceeding the snapshot budget, reversing time or omitting initialization fails the comparison. Preserve failures and predeclare any subsequent sample. Local verification reruns the comparison and checks canonical report bytes. Use the same executable and source revision. The inventory path hashes the complete compressed file twice even for a short prefix. Neither path authenticates a provider, checks the entire decompressed stream, interprets every administrative payload, or supplies independent vendor data. The external validation flag remains false.
