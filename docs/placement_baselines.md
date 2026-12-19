# Phase 5 placement baselines

The fitter creates five static owner maps over Nasdaq stock symbols. Stable
hash uses the first eight bytes of SHA-256 over `seed:XNAS:symbol`. Random uses
NumPy's seeded PCG64 output with uniform rejection sampling over sorted keys.
Volume, CPU, and individual peak use deterministic greedy packing. Daily
stock locates are resolved from the replay session's directory.

The feature table includes total job count, total declared work, and largest
individual work bucket. Totals across training dates are equivalent to
averages for placement because every stock uses the same day count, with
zero work on absent days. Buckets are anchored at the supplied session-open
time, including negative bucket indices for premarket jobs. Peak headroom
subtracts the sum of each worker's individual stock peaks from the bucket
duration. It describes a conservative capacity bound. Stock peaks may
occur in different buckets.

## Fit, resolve, and replay

Install NumPy in the Python environment used for placement and its integration
test. The default seed is 1729. Use real dates for approved archives and supply
the session-open time in nanoseconds since midnight. The date labels below
are example inputs.

```sh
cmake --preset dev
cmake --build --preset dev --target replay_rows

python3 -B python/placement/baselines.py fit --workers 2 \
  --open-ns 34200000000000 \
  --training 2026-01-05=train-1.tsv --training 2026-01-06=train-2.tsv > placement.json

python3 -B python/placement/baselines.py resolve placement.json target.tsv \
  --baseline peak --target-date 2026-01-07 > target-owners.json

python3 -B python/analysis/replay_receipt.py build/dev/replay_rows target.gz \
  --cost-ns 300 --workers 2 --owner-map target-owners.json > target-peak.tsv
```

Generate the training and target TSVs with the receipt runner. Resolution uses
only the target directory and archive identity. The declared target date must
follow the training dates and the target digest must differ from every training
archive. Unseen symbols use the stable hash for every method. The resolved map
records the canonical fit digest and target archive digest. The replay runner
checks the target archive digest before publishing and records the exact owner
map SHA-256 in mapped receipt schema v6. Default diagnostic replays retain
receipt schema v5.

Use `--costs` with a JSON file containing positive integer costs for
`A,F,E,C,X,D,U` to fit CPU and peak weights. Training weights default to one
per job. The replay currently uses a single constant service cost. Hold that
cost and the worker count fixed when comparing maps. Per-type market service
calibration and held-out market evaluation remain open.

## Experimental co-burst placement

Pass `--co-burst` to `fit` and `--baseline co_burst` to `resolve`.
The candidate keeps separate sparse work buckets for each training date.
In decreasing total-work order, it places each symbol on the worker with
the smallest increase in squared overload. A bucket contributes
`max(0, assigned_work_ns - bucket_ns)^2`. Ties use assigned work, assigned
symbol count, then worker ID. The five baseline maps remain available
under the same fit settings.

The fit records the candidate and CPU objectives in ns² and reports
whether the objective distinguished any worker choices. If every choice
has the same objective increment, the remaining tie-breaks reproduce
CPU placement. The objective measures modeled bucket overload. Quote
expiration comparisons use FIFO replay on a separate archive.

The synthetic checks cover aligned and shifted bursts, exhaustive objective
evaluation for a three-symbol fixture, and a full-recomputation greedy
reference on generated inputs. The candidate remains experimental. The
held-out market evaluation and the predeclared empirical promotion gate
remain open.

## Squared-load control

For a fixed set of buckets, overload packing penalizes only work above capacity. The smoothing control minimizes the sum of squared loads on those same workers and buckets. It uses the same greedy order and tie breaks with zero as the threshold. Positive work below capacity therefore still contributes to the control. For example, two simultaneous 8 ns jobs on a single worker in a 100 ns bucket have zero excess and a squared load of 256 ns². Splitting them gives 128 ns² and still zero excess.

Pass `--squared-load` to the baseline fit and `--baseline squared_load` to the resolver to inspect this map separately. Version 2 sensitivity reports include the control on each width and offset, with the squared objective, excess at actual capacity, and recoverable counts per day. It is diagnostic only. The original comparators, selection rule and frozen Phase 7 study remain unchanged.

## Development sensitivity and shifted-training control

Use receipts generated with the same worker count and constant service cost.
The command requires explicit training and development inputs. It does not
accept final evaluation inputs. Keep those archives separate.

```sh
python3 -B python/placement/sensitivity.py build/dev/replay_rows \
  --workers 2 --cost-ns 300 --open-ns 34200000000000 \
  --training 2026-01-05 train-1.tsv \
  --training 2026-01-06 train-2.tsv \
  --development 2026-01-07 dev-1.tsv dev-1.gz > sensitivity.json
```

The runner fits 10, 100, and 1,000 µs buckets with the session-open anchor
and with a half-bucket offset. It reports daily isolation-recoverable miss
counts for the candidate and three greedy baselines. It chooses a bucket
size from the anchored settings, preferring 100 µs and then smaller sizes
on ties. Half-bucket results are diagnostics. It chooses the comparator at
the anchored 100 µs setting, breaking ties by CPU, volume, then peak.

With the selected bucket size fixed, each control circularly rotates the
work of each stock within each five-minute training block and date using
an independent seeded whole-bucket offset. Sparse rotation preserves
total work and peaks within each block. Refits use the unmodified
development archives and the same worker count and cost. The report
checks that source jobs, quote versions, and isolated timings agree
across maps. It records daily counts, seeds, the aligned gain against
the fixed comparator, and the nearest-rank 95th percentile of shifted
gains. Both selections minimize the arithmetic mean of daily recoverable
fractions using exact rational comparisons. Gains are the mean daily
comparator fraction minus the candidate fraction. Multiply by 10,000 for
the reported rate unit. Missing or zero exposure invalidates selection. Every candidate
uses the same development days.

The default is 99 shifts. Fewer shifts can exercise the runner for
diagnostics. The synthetic integration test shows sensitivity to a
half-bucket offset and to the larger bucket, and checks repeat-run
identity. A gain beyond the shifted controls describes the development
comparison. Market validation remains open.

## Refit and lock the maps

This lock is for the separate synthetic development route. Retain the raw sensitivity report SHA-256 independently and supply it as `REPORT_PIN` in the shell. A pin computed from an already altered file cannot establish which settings were planned.

The freezer reconstructs all six settings and every requested rotation from the training receipts. For each distinct ownership assignment it independently replays every development job in ordinal order using the validated arrival, isolated completion and deadline. The candidate, comparator, controls, gains and all source metadata must match the full report before refitting. Version 1 development reports are checked against the earlier fields. Version 2 also binds the requested shift count and squared-load control. Pinning the original report guards against a consistent but different experiment. No evaluation input is used to reproduce these settings.

The lock uses the exact archive and receipt digests from the development
report. Provide every training and development receipt used in that
report and list evaluation dates separately. Evaluation archives and
receipts are only read after the lock is written.

```sh
python3 -B python/placement/lock_maps.py freeze sensitivity.json --report-pin "$REPORT_PIN" \
  --receipt 2026-01-05 train-1.tsv --receipt 2026-01-06 train-2.tsv \
  --receipt 2026-01-07 dev-1.tsv --evaluation-date 2026-01-08 \
  --output placement-lock.json

python3 -B python/placement/lock_maps.py resolve placement-lock.json eval.tsv \
  --method co_burst --date 2026-01-08 > eval-owners.json

python3 -B python/analysis/replay_receipt.py build/dev/replay_rows eval.gz \
  --cost-ns 300 --workers 2 --owner-map eval-owners.json > eval-replay.tsv
```

The lock freezes the service cost, worker count, seed, comparator, and
bucket settings. Simple baselines refit at the comparator reference
bucket size. Co-burst refits at the selected anchored size. Use
`--baselines-only` to omit the experimental map. Each map has a SHA-256
digest, and the lock binds those maps to the development report and the
predeclared evaluation dates. The command refuses to overwrite a lock.
Resolution reads the evaluation directory to apply the frozen owners and
stable fallback. Replay checks the resolved map digest and locked cost.

[The committed example](../configs/placement.synthetic.lock.json) freezes
the six maps from the synthetic integration fixture. To regenerate the
example at a fresh path, run:

```sh
python3 -B tests/integration/check_placement_sensitivity.py \
  build/dev/replay_rows --write-demo-lock /tmp/placement-demo.lock.json
```

Input gzip digests depend on the compressor and determine the receipt and
lock digests. This checkpoint freezes synthetic evidence. Market-data
calibration and the empirical candidate promotion gate remain open.

## Phase 7 market baseline lock

The [frozen protocol](analysis_protocol_v1.md) uses a separate fitter for
the five December 8–12, 2025 development receipts. It streams each receipt
once, verifies its digest and reconciles job counts against its inventory.
The fit uses job totals by symbol and needs no time buckets or quote outcomes.
Verify the source archive and its session date before supplying each receipt.
The receipt hash verifies its bytes, while the session date comes from the
source provenance and the supplied date label.

```sh
python3 -B python/placement/market_baseline_lock.py \
  --receipt 2025-12-08 data/development/2025-12-08.tsv \
  --receipt 2025-12-09 data/development/2025-12-09.tsv \
  --receipt 2025-12-10 data/development/2025-12-10.tsv \
  --receipt 2025-12-11 data/development/2025-12-11.tsv \
  --receipt 2025-12-12 data/development/2025-12-12.tsv \
  --output data/development/market-baseline.lock.json
```

Create the output in private storage. The fitter refuses to replace an
existing lock. It records CPU and stable-hash assignments for one, two and
four workers, the protocol and input digests, and the fixed target and top
100 lists. Each `fits` entry contains the baseline resolver's `fit` artifact,
its canonical `fit_sha256`, and an `owner_sha256` for each map. The top-level
`lock_sha256` covers the canonical lock body. Publish only the artifacts
covered by the applicable data terms.

Use the receipt runner's locked Phase 7 mode for the primary and worker-count
replays at the frozen 300 ns cost. Pass the lock body digest recorded in the
development manifest before evaluation, which is the `lock_sha256` field.
Supply a receipt for the verified target archive to resolve daily stock locates.
The resolver uses its archive digest and directory rows to complete the map.

```sh
python3 -B python/analysis/replay_receipt.py build/dev/replay_rows \
  data/evaluation/2025-12-16.gz --cost-ns 300 --workers 2 \
  --phase7-lock data/development/market-baseline.lock.json \
  --lock-sha256 "$recorded_lock_sha256" --target-date 2025-12-16 --baseline cpu \
  --directory-receipt data/evaluation/2025-12-16-directory.tsv \
  > data/evaluation/2025-12-16-cpu.tsv
```

The runner checks the recorded lock digest, frozen protocol, evaluation date,
fit and owner digests, cost, and worker count. The receipt includes the
resolved owner's map hash and is published only when the replayed archive
matches the archive identified during resolution. Use the same lock and
directory receipt with `--baseline hash` to produce the paired receipt.

## Warsaw Stock Exchange owner maps

The Warsaw fit uses the five WSELOB-2017 v1 order files. Adam Marszałek
published the dataset with Mendeley Data under CC BY 4.0. TickTangle derives
order-update counts and worker assignments from the original order tables.
[Dataset and downloads](https://data.mendeley.com/datasets/3g4mhdp899/1) ·
[CC BY 4.0 license](https://creativecommons.org/licenses/by/4.0/).

From the repository root, put the five `*_lob_2017_zlib.h5` files from the
dataset's `orders` folder directly under `data/wselob-2017/`. The fitter uses
Python 3.9 or later with NumPy, h5py and the Europe/Warsaw time zone database.

```sh
mkdir -p results/warsaw
python3 -B python/placement/warsaw_owner_maps.py \
  --data data/wselob-2017 \
  --training-date 2017-01-09 --training-date 2017-01-10 \
  --training-date 2017-01-11 --training-date 2017-01-12 \
  --training-date 2017-01-13 \
  --output results/warsaw/owner-maps.lock.json
```

The five-session fit uses the January 9–13, 2017 trading week.
The fitter checks the published SHA-256 for each order file and validates the
instrument, initial book reset, and timestamp order for each requested
Warsaw-local date. Equal timestamps are accepted in source order within a
file. Both maps use the same five instruments. CPU placement charges 300 ns
of modeled work per add, delete, modification or retransmission in the
distributed session tables. Reset records are counted separately. Stable hash
uses seed 1729 and venue identifier `XWAR`. Both maps are generated for one,
two and four workers.

The fitter writes a new, owner-readable and owner-writable lock with input
provenance and map digests. Keep it under ignored `results/` and keep the
downloads under ignored `data/`. Keep the map digests private too, since
the small set of worker assignments can be enumerated. This is a Warsaw
placement fit. The Phase 7 Nasdaq lock has its own inputs and protocol.

### Held-out Warsaw sessions

Use January 16–20, 2017, the trading week after the January 9–13 fit.
Evaluate both frozen maps on each session for one, two, and four workers.
Compare paired session-level p99 queue wait and the busiest worker's total
modeled work. Also record how many jobs waited, total queue wait, and maximum
queue wait. The one-worker runs must agree.

Record the original lock digest before looking at held-out outcomes. Keep the
pin alongside the private lock. From the repository root, run:

```sh
(
  umask 077
  set -C
  python3 -c 'import json, sys; print(json.load(sys.stdin)["lock_sha256"])' \
    < results/warsaw/owner-maps.lock.json > results/warsaw/owner-maps.pin
)
python3 -B python/placement/warsaw_held_out.py \
  --data data/wselob-2017 \
  --lock results/warsaw/owner-maps.lock.json \
  --lock-pin results/warsaw/owner-maps.pin \
  --evaluation-date 2017-01-16 --evaluation-date 2017-01-17 \
  --evaluation-date 2017-01-18 --evaluation-date 2017-01-19 \
  --evaluation-date 2017-01-20 \
  --output results/warsaw/held-out.json
```

The evaluator uses the original order files and checks their digests. Every
session must follow all training dates and contain valid data for all five
stocks. Within each session, each worker processes its updates in timestamp
order from an empty queue at 300 ns per update. Book resets are excluded,
as in the fit. Equal-time jobs assigned to the same worker all have the same
cost, so changing their order leaves the reported wait distribution
unchanged. The p99 uses the nearest rank across all jobs, including zero
waits. These are simulated queue metrics based on archived timestamps.
The report stays in ignored `results/` with owner-only permissions.

### Warsaw cost sensitivity

The cost sweep uses the dates in the private held-out report and applies the
same frozen CPU and stable-hash maps at each cost. It uses 50, 100, 225, 300,
375, 600, and 1,000 ns per update, with 600 and 1,000 ns as stress settings.
The evaluator requires the 300 ns run to reproduce the held-out report
exactly. The metric definitions and one-worker control are the same as in
the held-out comparison.

```sh
python3 -B python/placement/warsaw_held_out.py \
  --data data/wselob-2017 \
  --lock results/warsaw/owner-maps.lock.json \
  --lock-pin results/warsaw/owner-maps.pin \
  --baseline-report results/warsaw/held-out.json \
  --output results/warsaw/cost-sensitivity.json
```

The private report contains every session and cost, both maps' metrics, and
the paired CPU-minus-hash differences. The cost settings are simulation
assumptions. Keep the report and its provenance under ignored `results/`.

### Warsaw quote lifetime replay

Replay the verified WSELOB-2017 order tables using the native order book
and quote lifetime engine. The loader retains each instrument table's
one-based row ordinal and UTC timestamp. Within an instrument, Warsaw
identifies a live order by its order date and order ID. The replay supports
adds, deletes, modifications, retransmissions, and book resets. It
normalizes prices to integer ticks of 1/10,000 PLN. Modifications and
retransmissions of live orders retain fields marked as missing.

The fixed analysis window is 10:00–16:00 Europe/Warsaw, with 16:00 excluded.
Updates before the window build the opening book, and all table rows are
checked for valid ordering and lifecycle operations. The order tables
supply no explicit continuous-trading status. A reset, a missing side,
an unpriced resting order, a locked or crossed book, or the end of the
window ends the current quote episode. A version requires a bid or ask
price change after the first valid group in its episode. Equal timestamps
use the final price pair and last source row of the group. A version's
lifetime ends at the next price-changing group in the same valid episode.
An episode boundary censors the last version.

```sh
cmake --preset dev
cmake --build build/dev --target warsaw_quote_replay
mkdir -p results/warsaw
python3 -B python/placement/warsaw_quote_replay.py build/dev/warsaw_quote_replay \
  --data data/wselob-2017 \
  --replay-date 2017-01-16 --replay-date 2017-01-17 \
  --replay-date 2017-01-18 --replay-date 2017-01-19 --replay-date 2017-01-20 \
  --output results/warsaw/quote-lifetimes.tsv
```

Each session block identifies the date, instrument, source SHA-256, and
window bounds. Version rows give the barrier ordinal, barrier time, bid
and ask ticks, successor ordinal and time, lifetime in nanoseconds, and
censor reason. Each block also contains source action counts, exclusions,
and totals. The completed ledger ends with a SHA-256 and is published
locally with owner-only permissions under ignored `results/`.

### Warsaw quote lifetime misses

Score all eligible versions in the private Warsaw quote ledger. The scorer
verifies the ledger digest and joins both the barrier and successor to the
verified archive by date, stock, source row ordinal, and timestamp. The FIFO
queues start empty for each date and process the full session's supported order
updates. The ledger's 10:00–16:00 window determines which versions enter the
comparison.

A version expires if its barrier job finishes at or after its successor's
arrival. An expired version is intrinsic if the same stock's isolated FIFO
also misses the deadline. A version is isolation-recoverable if it expires
only in the shared FIFO. Censored versions are counted outside the eligible
denominator. The report shows paired rescues and new harms when moving from
stable hash to CPU placement, per-session and pooled counts, and rates per
10,000 eligible versions.

The primary comparison uses two workers at 300 ns per update. The report
also covers one and four workers and the full Warsaw cost grid. Within each
stock, equal timestamps follow table row order. Across stocks, the files
provide no shared sequence. The primary replay orders tied stocks by
ascending symbol, and a second replay uses descending symbol order.

```sh
python3 -B python/placement/warsaw_quote_misses.py \
  --data data/wselob-2017 \
  --lock results/warsaw/owner-maps.lock.json \
  --lock-pin results/warsaw/owner-maps.pin \
  --ledger results/warsaw/quote-lifetimes.tsv \
  --output results/warsaw/quote-misses.json
```

Keep the report, ledger, and owner maps under ignored `results/`. The scorer
writes the complete report with owner-only permissions.

### Tracing Warsaw recoverable misses

Trace every recoverable miss in the private score report. Use the same
owner maps, cost grid, worker counts, and two tie orders as in scoring.
The trace starts at the first job in the barrier's uninterrupted worker
busy period. Each preceding job identifies its stock, source row, action,
arrival, service interval, and remaining work when the barrier arrives.
Jobs that finished earlier can still have delayed jobs ahead of the barrier.

Replay the busy period once per rival with that stock's jobs removed.
Each result reports the barrier's finish advance and whether it finishes
strictly before the deadline. The report also lists the smallest sets
under inclusion whose removal rescues the quote. Multiple rival
removals can rescue the same miss, so pooled per-rival rescue counts
can overlap. Removing all rivals must reproduce the isolated finish.

```sh
python3 -B python/placement/warsaw_quote_miss_traces.py \
  --data data/wselob-2017 \
  --lock results/warsaw/owner-maps.lock.json \
  --lock-pin results/warsaw/owner-maps.pin \
  --ledger results/warsaw/quote-lifetimes.tsv \
  --score-report results/warsaw/quote-misses.json \
  --output results/warsaw/quote-miss-traces.json
```

The scorer reconciles trace counts with the original scores for each
stock, day, and replay setting. The report remains under ignored
`results/` with owner-only permissions.

### Exploratory Warsaw service-time stress test

Run the scorer and tracer with `--stress` to increase the modeled service
time while preserving the held-out arrivals, deadlines, frozen owners,
worker counts and both tie orders. The two controls are 300 and 1,000 ns.
The ten additional costs double from 2 to 1,024 microseconds per job.
The sweep was extended beyond 128 microseconds during exploration.
These hypothetical slowdowns do not estimate hardware performance.

```sh
d=results/warsaw
mkdir -m 700 "$d/extended"
python3 -B python/placement/warsaw_quote_misses.py --stress \
  --data data/wselob-2017 --lock "$d/owner-maps.lock.json" \
  --lock-pin "$d/owner-maps.pin" --ledger "$d/quote-lifetimes.tsv" \
  --output "$d/extended/stress-scores.json"
python3 -B python/placement/warsaw_quote_miss_traces.py --stress \
  --data data/wselob-2017 --lock "$d/owner-maps.lock.json" \
  --lock-pin "$d/owner-maps.pin" --ledger "$d/quote-lifetimes.tsv" \
  --score-report "$d/extended/stress-scores.json" \
  --output "$d/extended/stress-traces.json"
```

Compare both controls with the standard scores. The tracer checks the
report scope and cost grid to prevent mixing the two experiments.
At each cost, isolation uses that same service time. A quote can become
intrinsically late as cost increases, so recoverable counts can fall.
The first tested cost with a miss only identifies a sampled setting.
Avoid pooling counts across costs, maps or tie orders as distinct quotes.

### Diagnosing Warsaw stress misses

Repeat the stress tracer command above with `--stress --causes` and a fresh
`--output "$d/extended/causes.json"`. This regenerates the traces from the
frozen inputs and binds the explanation to their report digest.

For each recoverable miss, replay its worker queue after removing individual
rival jobs. Hold the observed quotes, deadlines, arrival order and service
cost fixed. Split rivals by whether they had finished at the target arrival.
The mechanism names identify which whole-group removals rescue the quote.
Either group can suffice, or jobs from both groups may be required.
A completed job can still have delayed the target's own earlier updates.

The minimum job count uses the earliest possible worker-ready time for
each number of rival jobs removed at each prefix. An earlier ready time
can never hurt a later FIFO finish. The example indices select one
minimum set in the trace's zero-based preceding-job list. A finish exactly
at deadline still misses. These hypothetical removals measure interference
and do not imply that real book updates can be discarded.

Compare maps and tie orders by date, symbol and barrier row within each
setting. Rival rescue counts can overlap. The distinct barrier count
deduplicates across all settings. Keep the entire report private.

### Interference-aware Warsaw owners

This exploratory fitter searches the five-stock universe exactly. It uses
the pinned baseline training dates and a separate training quote ledger.
Generate that ledger with the Warsaw replay command above, supplying one
`--replay-date` for each training day. Keep the baseline lock unchanged.

```sh
d=results/warsaw
mkdir -m 700 "$d/interference"
python3 -B python/placement/warsaw_quote_replay.py build/dev/warsaw_quote_replay \
  --data data/wselob-2017 --replay-date 2017-01-09 --replay-date 2017-01-10 \
  --replay-date 2017-01-11 --replay-date 2017-01-12 --replay-date 2017-01-13 \
  --output "$d/interference/training.tsv"
python3 -B python/placement/warsaw_interference.py --data data/wselob-2017 \
  --lock "$d/owner-maps.lock.json" --lock-pin "$d/owner-maps.pin" \
  --ledger "$d/interference/training.tsv" --output "$d/interference/owners.lock.json"
```

Each symbol stays on one worker. Enumerate partitions into exactly 1, 2
or 4 nonempty groups. Label groups by their first alphabetical member to
avoid counting worker permutations. For each date, replay each distinct
group once per stress-grid cost and tie order. Reset queues between days.
Use all supported updates to advance the clocks and score only eligible
quote barriers. Compare shared finishes with isolated finishes at the same
cost. Group scores add because workers have independent queues.

Minimize the following tuple in order.

1. Total recoverable misses across training dates, both tie orders and all
   twelve costs, including the two controls. Repeated scenarios count separately.
2. Total shared minus isolated finish time for eligible barriers at 300 ns
   across both tie orders.
3. Largest full-week job count assigned to any worker.
4. Alphabetically ordered groups for deterministic ties.

The private lock records the input digests, objective, scores and assignments
under `fits[workers].maps.interference`. Record its `lock_sha256` separately
before evaluation. Keep the ledger, lock and digest under ignored results.
The grid was informed by prior stress exploration. Use previously unseen
sessions for a fresh comparison. Training scores cannot establish generalization.
