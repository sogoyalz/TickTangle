# Owner checklist for the reduced Nasdaq study

No files were fetched. The [frozen protocol](../analysis_protocol_v1.md) governs this route. The [data guide](../design/04_DATASET_GUIDE.md) gives original locations and historical size estimates.

1. Document who can retain and process each archive, locations allowed, retention deadline, permitted aggregate release and review owner. Record provider receipt or authoritative checksum and date. No transfer or release based on a local hash alone.
2. Supply complete single-session Nasdaq TotalView-ITCH 5.0 binary gzip files. Development is December 8, 9, 10, 11 and 12 of 2025, including the two pilot dates. Evaluation is December 16, 17 and 18. No substitutes or early outcome inspection. Keep the originals read-only.
3. Under a private directory create inventory.json with schema 1, scope nasdaq_v1 and sessions keyed by all eight ISO dates. Each entry contains exactly file, provider, authorization, source_id, sha256 and stream_sha256. Use the provider's date-specific identifier, a reference to the authorization record, and separate lower-case SHA-256 values for compressed bytes and the entire decompressed frame stream including length prefixes. The generated [template](inventory.template.json) intentionally fails until completed. Check mappings independently before pinning. Example local integrity commands follow.

```sh
umask 077
set -o pipefail
D="$PWD/data/nasdaq"
df -h "$D" "$PWD/results"
for f in "$D"/S12{08,09,10,11,12,16,17,18}25-v50.txt.gz; do
  shasum -a 256 "$f"
  gzip -dc "$f" | shasum -a 256
done
```

4. The historical compressed inventory totals 87,594,198,154 bytes. Check current free space and quotas separately on all output and temporary volumes. Budget the archives, retained receipts, simultaneous databases, sort spill, native scratch, reports and a safety reserve. The local runner retains seven development receipts and 19 per evaluation date, or 64 for a complete run. A full independent reproduction adds another 64. The probe below measures a single development session. No extrapolation establishes feasibility.

Before a full session, follow the [local prefix procedure](../../pilot/README.md#verifying-an-authorized-local-range). Only the two pilot dates are eligible. Preserve the original independently recorded metadata pin and the first 4 KiB digest for each date. A range check cannot authorize acquisition or verify the remaining source.

For P2-T06, predeclare the frame count and run the [initialized book comparison](../synthetic_rehearsal.md#initialized-order-book-comparison) on an authorized local prefix. Use private scratch space for the temporary trace and a separate fresh attempt file for each run. Retain the input pin, executable identity, exit status, attempt and verification record. Preserve zero-update and rejected attempts. This diagnostic neither grants permission to enlarge a range nor clears the full-session checks. Record any same-date independent vendor validation separately.

5. Build as in the README. After permission, run the sizing command with a new output directory. It accepts either the full inventory or a one-date inventory with the same metadata for the specified development date. Supply the actual reserve available for other files using `--reserve-bytes` if known. A single-date inventory cannot be used for fit or evaluation.

```sh
set -e
umask 077
P="$PWD/build/wselob-venv/bin/python"
E="$PWD/build/release/replay_rows"
export TMPDIR="$PWD/results/tmp"
mkdir -m 700 -p "$TMPDIR"
export SQLITE_TMPDIR="$TMPDIR"
"$P" -B python/analysis/study_capacity.py results/sizing-dec08 \
    --inventory "$D/inventory.json" --executable "$E" --day 2025-12-08 --runs 2
```

Retain the printed pin as SIZING_PIN in the private decision record. Verify the sample with the same options, including any reserve. The reserve applies once to each modeled device.

```sh
"$P" -B python/analysis/study_capacity.py results/sizing-dec08 \
    --inventory "$D/inventory.json" --executable "$E" --day 2025-12-08 --runs 2 \
    --verify-pin "$SIZING_PIN"
```

Review `volume_scenarios` and `linked_sequence_projection_ns` in `results/sizing-dec08/capacity.json` and the [measurement assumptions](../synthetic_rehearsal.md#development-session-sizing). Retain every failed attempt. If any volume lacks space for the planned inputs, retention, unmeasured scratch and reserve, defer execution. Complete the eight-session inventory and evidence review before freezing. An observed size on one date does not bound the other seven.

For the [separate development pilot](../synthetic_rehearsal.md#two-day-development-pilot), use the December 8 sizing path and its retained pin for the freeze. Verify and record that freeze before reading December 9. After checking space for the additional pilot scratch files, repeat the sizing command with `--day 2025-12-09` and a fresh `results/sizing-dec09` directory. Verify that sample against its inventory with the sizing command and its own pin. For comparison, also supply the December 8 sizing folder and pin with `--training` and `--training-pin`. Follow the linked verification commands in the pilot procedure. Keep both sizing folders, both manifests and all four independently saved digests. Review the three windows and each witness against the [pilot decision table](../design/05_PHASE_ZERO.md). Record the owner decision separately. No December 16–18 input belongs in the pilot.

After sampling, run the [storage planner](../synthetic_rehearsal.md#planning-across-development-sessions) on the planned output device. Use the measured inventory path and executable and set MULTIPLE and RESERVE explicitly. Keep the first pin in SIZING_PIN. Combine additional sample dates only if all use the same inventory. Preserve the source scope and never add an evaluation date.

```sh
"$P" -B pilot/storage_plan.py results/storage-plan \
    --inventory "$D/inventory.json" --executable "$E" \
    --sample 2025-12-08 results/sizing-dec08 "$SIZING_PIN" \
    --runs 2 --multiplier "$MULTIPLE" --reserve-bytes "$RESERVE"
```

6. Check pilot gates separately. With sufficient space, freeze all W=1,2,4 assignments, 300 ns costs and target/top-100 sets. Review the December 12 in-sample join, boundaries, source inventory, maps, CPU and volume equivalence, environment, and capture the printed manifest digest in an independent dated record before evaluation. An incomplete run exits nonzero. Never treat its printed pin as a valid release.

```sh
set -e
run_study() { "$P" -B python/analysis/study.py "$@"; }
run_study freeze results/dev-v1 --inventory "$D/inventory.json" --executable "$E"
```

7. After the independent release checks, set FIT_PIN to the reviewed digest. The evaluation command runs both arms, all seven costs, W=1 and W=4, and nested service diagnostics in one schedule. It never selects a favorable subset. Keep the directory sealed until validation. Set RESULT_PIN to the printed evaluation digest.

```sh
run_study verify results/dev-v1 --pin "$FIT_PIN"
run_study evaluate results/eval-v1 --inventory "$D/inventory.json" --executable "$E" --frozen results/dev-v1 --pin "$FIT_PIN"
run_study verify results/eval-v1 --pin "$RESULT_PIN" \
    --frozen results/dev-v1 --freeze-pin "$FIT_PIN"
run_study render results/tables-v1 --frozen results/eval-v1 --pin "$RESULT_PIN" \
    --development results/dev-v1 --freeze-pin "$FIT_PIN"
```

The verify command for a freeze rebuilds the five training inventories and the two-arm development join. The evaluate command repeats that check before opening evaluation sources. A linked evaluation check reads all 64 receipts and reconstructs all assignments, 27 paired cells and nested workloads. Linked rendering repeats that work. The validator opens one mapped pair at a time. Allow additional elapsed time and temporary SQLite space for these passes. The linked time projection includes its repeated receipt reads and timing sorts. Allow additional time for actual fitting, joins and rendering. An evaluation-only check cannot recover the training rank or attest the actual assignments. Always use both independently saved pins for research review.

Repeat with fresh output names and the same immutable inputs. Check numerical tables with diff -qr. Keep failed folders, command logs and reasons even if interrupted before final manifest creation. A protocol change or exploratory exposure requires disclosure and new approval. No local command authenticates a provider or independently establishes permission.

For a complete evaluation, inspect the generated REPORT.md and report_manifest.json in the tables directory. Cross-check the evaluation digest, daily counts, eligibility, harms, omissions, exposures and practical decision before any interpretation. For an incomplete evaluation, keep every directory. Use the [diagnostic command](../synthetic_rehearsal.md) only for a pinned evaluation with stable configuration. It provides the attempt ledger without a three-day estimate.

### Development timing before any cost decision

Once the owner has verified access, inventory pins and resource limits, record the intended development window and split before launching the [archive timing check](CALIBRATION_GUIDE.md#binding-archive-timings-to-development-inputs). Use the complete prefix, a fresh attempt folder and a matching Release build. Retain the source inventory pin, plan, process status, complete CSV, expected block census and report digest. Review every invalid attempt and holdout. The timing check rejects evaluation dates. Per-type measured costs remain outside the frozen v1 comparison.
