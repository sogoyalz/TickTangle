# Warsaw evaluation procedures

The [runner](../../python/placement/warsaw_three_map.py) validates the original baseline lock, interference lock, training ledger and independent pin files. Freeze regenerates the maps on training only and compares the ledger bytes. It binds the calendar, source hashes, code, runtime, executable, workers, grid and tie orders. Evaluation rechecks this binding without refitting. It joins each day's barrier positions once and shares the same jobs, deadlines and isolated finishes across all maps. It records three directed comparisons, including harms, at both tie orders, twelve costs and three worker counts. Primary descriptive setting is ascending symbol order, 300 ns, two workers. Any invalid or zero-exposure day suppresses pooled effects. A separate fresh file retains the reason.

The [synthetic HDF5 test](../../tests/integration/check_three_map.py) exercises the whole path, forbids refitting, tests calendar edits, repeats evaluation, checks one-worker agreement and injects a failed day. Synthetic output does not establish a placement advantage.

## Before any new market run

Obtain scope and data-use approval and a documented exposure review. A private calendar has schema 1, scope warsaw_three_map, sorted distinct evaluation_dates and excluded_dates in ISO format, authorization_reference and exposure_review_reference. Choose a horizon prospectively. Every skipped common date after January 20 must be recorded as excluded. Retain approvals and an independently timestamped pin. The program checks the supplied references and content, but cannot verify their truth or when the calendar was first chosen.

```bash
umask 077
D=results/warsaw
W=python/placement/warsaw_three_map.py
P=build/wselob-venv/bin/python
inputs=(--data data/wselob-2017 --executable build/rem-verify/release/warsaw_quote_replay
  --baseline "$D/owner-maps.lock.json" --baseline-pin "$D/owner-maps.pin"
  --interference "$D/interference/owners.lock.json" --interference-pin "$D/interference/owners.pin"
  --training-ledger "$D/interference/training.tsv" --calendar "$D/reviewed-calendar.json")
"$P" -B "$W" freeze "${inputs[@]}" --output "$D/prospective.json"
# Proceed only after independent recording of lock_sha256 in prospective.pin.
"$P" -B "$W" evaluate "${inputs[@]}" --precommit "$D/prospective.json" --precommit-pin "$D/prospective.pin" --output "$D/attempt-01.json"
```

## Rehearse all three maps offline

Use the project Python environment with NumPy, h5py and Warsaw time-zone data. Build the Release replay target as described in the [project instructions](../../README.md). Choose a new output location. The following commands generate all order tables from scratch.

```sh
umask 077
mkdir -p results
P="$PYTHON"
D=results/generated-warsaw
"$P" -B tests/integration/check_warsaw_study.py build/release/warsaw_quote_replay "$D"
"$P" -B tests/integration/check_warsaw_fit.py "$D" results/generated-warsaw-search.json
```

Set the executable path to your build's warsaw_quote_replay if it differs. Read `study/report/REPORT.md` under D. The first command uses only generated tables for five instruments. It creates five training dates and five evaluation dates. February dates are fixture labels and do not nominate market sessions. The scalar reference merges jobs in source order with each ticker priority, retaining pre-window work. It checks all three placements at every cost, worker count and date. All rates use eligible price changes. The constructed workloads deliberately include different exposures and show why equal-day and pooled effects can have opposite signs.

Three further folders contain negative controls. One copies a training workload into the evaluation calendar, one repeats an evaluation workload, and one contains no eligible versions on a date. Each must retain all dates and suppress all estimates. The second command enumerates the labelled placements, removes worker permutations and solves the FIFO recurrence using a maximum over prior arrivals. It verifies the fitted partition, score, peak and tie break from training only, then checks identical assignments across the four evaluation scenarios. It also compares the three-map feasibility test with enumerated binary miss patterns.

## Validate a saved comparison

The calendar stays at schema 1. The prospective precommit and evaluation are now schema 2. Earlier reports remain historical. They lack the new bindings and are ineligible for this reader. Do not rewrite historical plans, change previously exposed dates into unseen dates or silently refreeze after observing outcomes. Real evaluations still require the approvals and independent precommit above. The fixture runner reads its own pins solely for automated testing.

Use the original precommit digest and a separately retained report_sha256. The following report commands work without opening any HDF5 archive. Use a fresh report folder. Save the printed report-manifest digest separately as REPORT_PIN.

```sh
set -- "$REPORT_DIR" --plan "$PRECOMMIT" --plan-pin "$PLAN_PIN" \
    --result "$EVALUATION" --result-pin "$EVALUATION_PIN"
"$P" -B pilot/warsaw_report.py build "$@"
"$P" -B pilot/warsaw_report.py verify "$@" --pin "$REPORT_PIN"
```

The [reader](../../pilot/warsaw_report.py) requires exact calendar coverage, the original analysis code hashes and the same input kind. Check `manifest.json` for the complete flag. A verified diagnostic may still be incomplete. The reader keeps reasons and dates in a diagnostic and emits no effect tables for an incomplete comparison. Valid studies include all settings, daily transitions, delays and useful time, plus primary instrument-level counts. In the daily table the candidate is evaluated against the reference. A rescue counts a reference-only miss. A harm counts a candidate-only miss. Per 10,000 rates use rescues minus harms. An equal-day summary averages daily rates. A pooled summary divides summed net rescues by summed exposure and multiplies by 10,000. Both are descriptive.

The projected workload identity covers each symbol's ordered arrival offsets from 10:00 local time, source row indices, eligible barrier indices and successor offsets. It excludes date, worker and cost. A collision with training or an earlier evaluation projection blocks the summary, even when the archive labels differ. This conservative check can flag different raw histories with identical modeled jobs and deadlines. The file digest and quote ledger identify the sources separately. These controls cannot prove independent provider origin or a lack of prior exposure elsewhere.

The [arithmetic validator](../../python/placement/warsaw_validation.py) checks per-instrument counts, exposure, own-symbol clocks, one-worker agreement, timing identities, transitions and daily totals. For each pair, subtract rescues from reference misses to obtain the intersection of their recoverable miss sets. The intersection of all three sets must admit a nonnegative count for each of the eight possible patterns, excluding intrinsic misses from the available population. Pairwise agreement alone is insufficient. Verification of the saved aggregates cannot recover a missing source event. Independently replay approved inputs for that check.
