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
