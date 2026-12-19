# TickTangle synthetic source rehearsal

This private review copy runs offline using artificial inputs. It contains C++20 and Python source, tests, a synthetic placement lock, and an exact plain-text copy of the governing protocol for identity checks. The historical protocol refers to design documents outside this copy. The base commit identifies the parent of the working copy. SOURCE_MANIFEST.json records the actual file digests. Verify its SHA-256 against the separately retained export receipt before trusting the copy. A digest alone cannot establish authorship.

Use CMake 3.21 or newer, Ninja, C++20 with threads and zlib development headers. Use a Python 3.9+ environment with SQLite 3.25+ window functions, NumPy, h5py and IANA time zones. Run from this directory with the intended interpreter active. Use fresh output paths.

```sh
umask 077
python3 -B pilot/demo.py
python3 -B pilot/skew.py
python3 -B pilot/decimal_rehearsal.py decimal-run
python3 -B -m unittest discover -s tools
python3 -B -m unittest discover -s pilot
python3 -B -m unittest discover -s python/oracle
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE="$(command -v python3)"
cmake --build build -j 3
ctest --test-dir build --output-on-failure
python3 -B tools/synthetic_rehearsal.py build/replay_rows rehearsal
python3 -B tests/integration/check_warsaw_study.py build/warsaw_quote_replay warsaw-check
python3 -B tests/integration/check_warsaw_fit.py warsaw-check warsaw-search.json
python3 -B python/analysis/study_capacity.py sizing --inventory rehearsal/data/inventory.json --executable build/replay_rows --runs 2
python3 -B pilot/rehearse_traffic.py build/replay_rows pilot-run
python3 -B pilot/study_stress.py build/replay_rows wide-run
python3 -B tests/integration/check_manuscript.py build/replay_rows rehearsal/1 wide-run paper-check
```

The example compares an update's completion on a shared worker with its completion behind only its own symbol. Finishing at the next price change already counts as late. The rehearsal builds eight generated sessions, freezes training assignments, evaluates three dates against identical eligible versions, verifies manifests and compares every output file from two runs. A successful run writes rehearsal/verified.json. The same executable, platform and environment are required for byte comparisons. Clock readings from the native timing tests are excluded. These tests cannot support market, trading or production claims.

Retain any failed output directory. Keep all experimental outputs local. No redistribution permission or provider access is implied. The Warsaw adapters reference the WSELOB 2017 dataset, DOI 10.17632/3g4mhdp899.1. Their tests generate temporary substitutes. This copy includes no session data or fitted market placements.

Open rehearsal/1/tables/REPORT.md for the synthetic comparison and its sensitivity tables. The report manifest binds every table and figure to the evaluation. The runner compares contents across both directories. Missing reports, mismatched contents and incomplete evaluations are failures. Synthetic dates, daily effects and the practical decision only demonstrate the arithmetic. Model eligibility does not qualify hardware measurements.

The sizing command measures one generated development day. Save its printed digest as SIZING_PIN and repeat the command with `--verify-pin "$SIZING_PIN"`. This rechecks the original inventory, archive, program and settings, validates the receipt and regenerates its bytes into a hash without changing the folder. The offline runner performs this step automatically. Inspect volume_scenarios in sizing/capacity.json for logical replay storage, per-device reserves, temporary copies and SQLite space. SQLite's directory is a hint. Check shared pools, quotas and sort space separately. Timings and disk availability are host observations and are excluded from the byte comparison. Never extrapolate this tiny example to a real session.

The traffic rehearsal generates a separate two-day pilot. It freezes hash, count and individual-peak assignments on the first session. It then runs the second session twice with fixed assignments. Inspect pilot-run/first/decision.md, the lifetime distribution and occupancy heatmap. Both sessions are artificial and deliberately too small for a traffic decision. Keep the four printed digests separately from their files for later verification.

The native integration test also recomputes the raw synthetic trials and checks the uncertainty around deadline equality. For a separate optional diagnostic run `python3 -B python/analysis/native_experiment.py build native-run`. Record SHA-256 for each schedule's report.json independently. Use `python3 -B pilot/clock_review.py native-run/aligned aligned-review --pin "$ALIGNED_PIN"` and repeat with staggered and its own pin. The bands are sensitivity limits. Failed gates continue to withhold performance claims.

To keep a per-seed record of the archive test, run `python3 -B tests/integration/check_archive_oracle.py build/replay_rows --ledger archive-seeds.jsonl` in the private copy. The test compares generated, initialized three-instrument sessions against an offline scan book and rejects one invalid edit per seed. Use a fresh filename on each run. A failure leaves the seed and error available for investigation. The placement test also rebuilds every candidate, squared-load diagnostic and shifted control from receipts before allowing a synthetic refit. Neither procedure opens a provider archive.

The wide study generates a fresh eight-session calendar. It trains on 104 equal-work instruments, reverses directory order for evaluation and adds one new rival. The expected owner of each training name under CPU packing is its sorted zero-based position modulo the worker count. Each synthetic burst begins idle with one rival job before a target change at the same time. That change finishes after one service cost on a separate worker or two costs on the same worker. This lets the generator check timing, rescues, harms, block omissions and all three nested workloads independently of the study implementation. Inspect wide-run/verified.json and wide-run/tables/REPORT.md. An intentionally adverse day must defeat the practical rule even with a positive mean and enough pooled exposure. No historical input is used.

Read paper-check/wide/MANUSCRIPT.md for the larger synthetic comparison and paper-check/tiny/MANUSCRIPT.md for a case with insufficient instrument exposure. The last command rebuilds both papers from receipts with archive access disabled in the study module. It challenges the validator with incomplete and altered inputs in separate directories. It takes pins from generated fixtures for this test only. For research use retain the original freeze, evaluation and paper pins independently. A self-consistent test fixture cannot authenticate a provider.

The decimal rehearsal writes two artificial sets of five depth-ten pairs. A nanosecond grid supports the strict and diagnostic passes. The picosecond fixture must trigger a recorded strict rejection before its separate exact diagnostic. Each accepted input is checked using both ticker priorities, byte-level source digests and independent rational-time and service calculations. Inspect decimal-run/verified.json for the generated inventory. No original sample data is included.

The separate Warsaw demonstration creates five generated HDF5 archives per scenario. It reconstructs three fixed maps and compares all settings with a scalar FIFO replay. Read warsaw-check/study/report/REPORT.md. A training copy, a repeated evaluation session and a zero-exposure day produce separate withheld reports. Those examples retain every scheduled date. The demonstration supplies its own pins solely for testing. No generated date establishes unseen exposure.

The independent search check enumerates all 26 distinct partitions across the three worker counts and scores them on the generated training week only. It also checks the feasibility of all small three-map transition tables against enumerated binary outcomes.

## Automated clean review

Keep this source folder pristine. Use a separately trusted copy of tools/offline_review.py or first verify its bytes against the independently recorded script digest. Run outside the source folder, using the intended Python environment and an absolute direct path to each folder. Replace the environment variables with the export directory, trusted script path and separately retained SHA-256 of SOURCE_MANIFEST.json.

```
python3 -I -B "$CHECKER" verify "$SOURCE" --pin "$SOURCE_PIN"
python3 -I -B "$CHECKER" run "$SOURCE" first --pin "$SOURCE_PIN"
python3 -I -B "$CHECKER" run "$SOURCE" second --pin "$SOURCE_PIN"
python3 -I -B "$CHECKER" compare first second --pins "$FIRST_PIN" "$SECOND_PIN"
```

Each successful run prints the digest of its review.json last. Record those two digests independently as FIRST_PIN and SECOND_PIN. Preserve unsuccessful directories and their step logs. The runner copies verified files into a fresh tree and runs the generated studies, tests and build with fixed commands. It needs locally installed tools and dependencies. It does not create a network sandbox. Keep the original export separate from build products and never run an untrusted source bundle.

The comparison rechecks the logs, programs, listed sources and 103 deterministic files. These cover the decimal exercise, 45 pilot outputs, both manuscripts, their tables and figures, and the four Warsaw report cases. It reports environment and executable equality separately. Timestamps, observed performance, resource estimates, raw logs and build-specific manifests are excluded from cross-run equality. Different Python, compression or numeric library versions may change bytes. Investigate differences and retain both runs. A matching copy cannot establish independent execution, permission or market validity.

## Optional order diagnostic

On an otherwise idle host, use the Release native_timing executable. The diagnostic creates its own attempts and report directories. The second printed pin binds the attempts.

```
python3 -B pilot/calibration_order.py run build/native_timing order-attempt order-review
python3 -B pilot/calibration_order.py review order-attempt repeat-review --pin "$ATTEMPT_PIN"
diff -qr order-review repeat-review
```

Every launch uses generated workloads only. Retain the original plan digest, attempt digest and report digest separately. Repeat the review with the exact source and numeric environment. Do not repeat measurement to select favorable checks. The 20% holdout limit and 300 ns model assumption remain fixed. The additional classification and native repeat scripts require separately recorded clock and timing pins and are excluded from automated comparisons.

## Checking initialized timing blocks

The calibration.source_blocks test generates 12 archives and checks 24 windows against the native order book. Run it alone with `ctest --test-dir build -R '^calibration[.]source_blocks$' --output-on-failure`. It checks source ordinals, the number of distinct instruments, the live order count on the first use of each instrument in a block, all seven update counts, and a short final block. It also tests the fitting arithmetic with known synthetic durations and exercises process and file failures. Measured durations are excluded from cross-build comparisons. The standalone copy only accepts synthetic inventories.

## Linked receipt verification

Both generated study runners now pass the independent development pin and folder to verification and rendering. The linked check reconstructs all five training days and their owner maps, checks the in-sample join, then rebuilds the paired results and nested workloads for every later date. It reads 64 saved receipts. No historical input or market archive is needed for this check.

```
python3 -B python/analysis/study.py verify rehearsal/1/run --pin "$RESULT_PIN" --frozen rehearsal/1/fit --freeze-pin "$FIT_PIN"
python3 -B python/analysis/study.py render rebuilt-tables --frozen rehearsal/1/run --pin "$RESULT_PIN" --development rehearsal/1/fit --freeze-pin "$FIT_PIN"
```

Use the corresponding manifest_sha256 values from the generated manifests only for this practice exercise. For actual research, keep the independently recorded pins outside both folders. An evaluation-only check reconstructs paired outcomes from 57 receipts and checks the target-only and full workloads. It cannot recover the training rank, authenticate the selected maps against the development set, or independently regenerate the intermediate workload. Supply both pins for those checks. Incomplete runs retain their original files. Only the diagnose command can generate an attempt table from a compatible incomplete evaluation.

## Storage scenarios

Use the same separately saved sizing pin and the same inventory and executable as the sample. This example projects two sequential generated runs at an illustrative size. Choose the multiplier and reserve explicitly for each scenario.

```sh
python3 -B pilot/storage_plan.py storage-example --executable build/replay_rows \
  --inventory rehearsal/data/inventory.json --sample 2025-12-08 sizing "$SIZING_PIN" \
  --runs 2 --reserve-bytes 0 --multiplier 3
```

Repeat the sample argument with a unique development date, folder and pin for each additional measurement. The plan verifies every sample and uses separate maxima for retained receipts, SQLite and native scratch. It identifies unsampled days, estimates deficits for the current storage layout and reports the number of whole multiples that fit after the reserve. Exit 2 means a modeled shortfall. Exit 1 means incomplete verification. A successful projection grants no permission to evaluate. Generated calendars can vary substantially between sessions. The selected multiplier is a planning assumption.

## Verifying both pilot days

The pilot uses version 2 manifests. Read S1_PIN, S2_PIN, FREEZE_PIN and REPORT_PIN from the four independently saved lines in the rehearsal log, in order. Run the following from the copy root. The commands read only generated pilot receipts and saved outputs.

```sh
python3 -B pilot/development.py verify pilot-run/freeze --pin "$FREEZE_PIN" \
  --sample pilot-run/training/sample --sample-pin "$S1_PIN"
python3 -B pilot/development.py verify pilot-run/first --pin "$REPORT_PIN" \
  --sample pilot-run/comparison/sample --sample-pin "$S2_PIN" \
  --frozen pilot-run/freeze --freeze-pin "$FREEZE_PIN" \
  --training pilot-run/training/sample --training-pin "$S1_PIN"
```

The linked check repeats the fit on day one and regenerates both days with scalar FIFO clocks. Allow temporary storage for one reconstructed day and SQLite files. Giving only a manifest pin checks the local ledger, counts, worker balances and decision. It cannot resolve training ownership or recover missing jobs. Use linked verification before relying on the outputs.

In paired.csv, positive net means fewer recoverable misses than hash over the same window. Utilization in utilization.csv counts work executed inside the window, including carried work. The removals.csv rows show separate interventions for up to ten competitors per witness. Several interventions can rescue the same version. Keep their effects separate.

Run `ctest --test-dir build -R '^orderbook[.]prefix_oracle$' --output-on-failure` to isolate the bounded session comparison. It generates records from session open, checks native live orders and both price sides against a Python scan after each displayed update, then tests changed rows, range metadata and failed writes. This source copy accepts synthetic provenance only. No market files are needed.
