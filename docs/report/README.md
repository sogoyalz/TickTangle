# A private report from replay receipts

The [frozen study](../analysis_protocol_v1.md) asks whether packing symbols by prior workload helps a two-worker feed handler finish more price changes before the next change. The manuscript commands use a completed development freeze and a matched evaluation. They require the replay binary for its identity. They read the receipts without opening the original archives.

## Generate an example offline

Use the [build and test instructions](../../README.md). In the project root, choose a new parent directory and run the following in the Python environment used by CTest.

```sh
umask 077
mkdir -p results
exe=build/release/replay_rows
root=results/paper-example
mkdir "$root"
python3 -B tools/synthetic_rehearsal.py "$exe" "$root/tiny"
python3 -B pilot/study_stress.py "$exe" "$root/wide"
python3 -B tests/integration/check_manuscript.py "$exe" "$root/tiny/1" "$root/wide" "$root/check"
```

Open `check/wide/MANUSCRIPT.md` and `check/tiny/MANUSCRIPT.md` under the new directory. Both studies are artificial. One demonstrates a positive average with a day that fails the loss limit. The other has too little instrument exposure for the practical decision. The test deliberately writes rejected examples alongside the two successful reports. Fixture pins come from local generated files.

## Reconstruct an existing study

Use independently retained freeze and evaluation pins from the study runner. Keep the same executable, source tree and environment. Existing attempts that lack the cost-independent ledger identity require a fresh authorized replay in a new directory. Never edit a frozen receipt to insert new evidence.

```sh
umask 077
set -- "$PAPER" --fit "$FIT" --run "$RUN" --executable "$EXE" \
    --freeze-pin "$FREEZE_PIN" --evaluation-pin "$EVALUATION_PIN"
python3 -B pilot/manuscript.py build "$@"
```

Save the printed digest separately. To verify, set the same positional arguments and use the retained digest.

```sh
python3 -B pilot/manuscript.py verify "$@" --paper-pin "$PAPER_PIN"
```

Verification reconstructs the report in a new temporary directory, then compares all file digests and the manifest bytes. It checks the seven development receipts and 57 evaluation receipts, rebuilds the development assignment and smoke comparison, and reconciles every setting and date against the original paired observations. A second scalar replay on directory jobs checks primary misses and transitions. Identical changes to both arms must also agree with the original session ledger, including prices, masks, successor and barrier identities. No hardware measurement enters this replay.

The manuscript reports both equal-day and pooled effects. For each day divide rescues minus harms by eligible versions and multiply by 10,000. Average the three rates for the primary effect. Pooling instead divides summed net rescues by summed exposure. The practical rule uses exact counts. The first rescue and first harm in source order illustrate finish times relative to the next price change. An absent transition has no witness. The lifetime plot uses a logarithmic horizontal axis and the CSV retains every distinct lifetime and its multiplicity. Service occupancy clips the service intervals to regular hours, retaining work that began earlier.

Retain all attempts, including failures. A directory missing its final `paper.json` is incomplete. Check both the input manifests and the study authorization independently. Reproduction from receipts cannot establish provider origin, recover omitted raw messages or demonstrate performance on a new date. P9-T01 and P9-T04 still require authorized evidence, a signed scope decision and review before the draft can describe actual market results.

## Check timing classifications separately

This optional P4-T02 check uses only the larger generated study and a saved [synthetic native launch](../synthetic_rehearsal.md#native-development-measurements). Set FIT and RUN to the larger rehearsal's fit and run directories. Use their original pins and the separately retained SHA-256 of the native launch report. The diagnostic reads the probe and raw trials again and records the original gate decision.

```sh
python3 -B pilot/classification.py --fit "$FIT" --evaluation "$RUN" --executable "$EXE" \
    --freeze-pin "$FREEZE_PIN" --evaluation-pin "$EVALUATION_PIN" \
    --launch "$LAUNCH" --clock-pin "$CLOCK_PIN" --output "$BANDS"
python3 -B tests/integration/check_classification.py "$BANDS" "$CLASSIFICATION_PIN"
```

Use the digest printed by the first command as CLASSIFICATION_PIN. For shared finish f, own finish o and deadline n, delay is f − o. Every eligible expiration satisfies 1[f ≥ n] = 1[o ≥ n] + 1[o < n ≤ f]. The CSV partitions the signed margin f − n into below −ε, [−ε, 0), equality, (0, ε] and above ε. A finish can change classification within ±ε exactly when −ε ≤ f − n < ε. The upper boundary is already late at its earliest possible finish. The chosen ε is the larger of the probe's minimum positive clock step and p99 read-pair time. It supplies an illustrative width only. It cannot estimate exchange timestamp error, turn model clocks into measurements or qualify a failed machine trial. The nominal frozen endpoints remain unchanged.

Rows are split by barrier arrival into early, middle and late, after full-session replay. Job dominance includes non-barrier jobs. Censored versions reconcile separately and never enter a margin bin. Empty cells retain zero counts. The test derives expected counts from the constructed bursts, including delay inherited by the second change, and separately exercises each boundary.

## Source review before sharing

Use a pristine [source export](../synthetic_rehearsal.md) and its separately saved digest before any build writes to that folder.

```sh
python3 -B tools/review_source.py "$COPY" --pin "$SOURCE_PIN" --out "$REVIEW"
python3 -B tests/integration/check_source_review.py "$COPY" "$SOURCE_PIN"
```

The local JSON compares every listed byte with a fresh export, classifies it against the base Git tree, and inventories import names, angle-bracket includes and installed NumPy and h5py notices. It excludes names of contributors and machine paths by design. Review local edits and additions for attribution. Review the build tools, C++ dependencies, HDF5, zlib and any binary distribution separately. Static scanning can miss dynamic imports, transitive dependencies or copied material. The report always leaves release authorization false. Keep the review and generated study outputs outside the source copy. No peer review, data access or distribution is requested by these commands.
