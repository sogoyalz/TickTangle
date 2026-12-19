# Rebuild the private workspace

Run these commands from the root of a trusted TickTangle checkout. They use generated sessions only. No market calendar, account, download, web server or publication step is involved. The output contains local paths, tool identities and host diagnostics. Keep the entire directory private.

## Start a fresh build

Use macOS or Linux, Python 3.9+ with NumPy, h5py, SQLite window functions and time zone data, CMake 3.21+, Ninja, zlib development headers, C++20 with threads, Git and a current Node with Web Crypto. Use the same interpreter throughout. The example assumes it is available as `python3`. The optional last stage also needs locally installed Playwright and Chromium. The runner never installs packages.

The December 18 build used Python 3.9.6, NumPy 2.0.2, h5py 3.14.0, CMake 4.5.1, AppleClang 21 and GNU 16.2 with Node 26.15 and Playwright 1.64.1. These are observed versions. On a new machine with a trusted local wheel directory and compatible Python, prepare an isolated environment offline as follows.

```sh
umask 077
mkdir -p build
python3 -m venv build/workspace-env
. build/workspace-env/bin/activate
python3 -m pip install --no-index --find-links "$WHEEL_DIR" numpy==2.0.2 h5py==3.14.0
```

Skip environment creation when using an existing compatible interpreter. If Playwright is installed outside the normal Node search path, set `NODE_PATH` to its local parent modules directory. To check the optional browser runtime without downloading anything, run the following command.

```sh
node -e "const pw=require('playwright'); require('node:fs').accessSync(pw.chromium.executablePath(), require('node:fs').constants.X_OK)"
```

Check the build tools and run the local workflow.

```sh
umask 077
mkdir -p build
python3 -B tools/workspace.py doctor
python3 -B tools/workspace.py build build/private-run
```

The second Python command rebuilds everything through the offline product. Supply `--compilers clang++ g++-16` to both commands to select particular drivers. Default discovery prefers a versioned GCC as the second compiler. Check the actual compiler identities in each configure log. On some hosts two compiler names resolve to the same toolchain.

For a single run including browser checks, append `--through browser` to the build command. For a shorter checkpoint, use `--through core`. The workspace must be a new direct path under an existing directory. Use a local filesystem with advisory locking. Keep the checkout, interpreter and tool paths stable while it runs.

## Find the outputs

| Stage | Checks and outputs |
| --- | --- |
| core | Review the restricted source export. Build in two separate trees, run CTest, Python suites, the synthetic pilot and both study routes. Compare deterministic outputs. See `first/ctest.log`, `second/ctest.log` and both `review.json` files. |
| measure | Record host diagnostics, run native schedules, wait at least 60 seconds, repeat and review all 16 gates. See `review/HARDWARE.md` and the launch logs. Failed timing gates stay visible. |
| tests | Check the generated replay sessions, book, interference, placement, timing, calendar, Warsaw fixture and visibility matrix. Compare browser calculations with native and Python references. |
| product | Open `TickTangle.html` locally for the full app. `TickTangle-private.zip` contains the portable study, source and manuscript. The runner builds the archive twice, compares bytes and verifies it. `portable.html` is the page extracted from that archive. It omits machine-specific measurements. |
| browser | Exercise local source, full and portable pages in headless Chromium. Check network requests, playback, imports, exports, several viewport sizes and evidence views. |

The runner prints the stage directory and its SHA-256 receipt pin on each completed stage. Retain each pin separately from the workspace. The ZIP has its own pin in the verified product details. Pins establish consistency with a retained record. They cannot authenticate a provider or prove that the code was independently reviewed.

## Verify or continue

Set `PRODUCT_PIN` to the previously recorded product stage pin. Use the actual printed folder name, including any retry suffix.

```sh
python3 -B tools/workspace.py verify build/private-run/product --pin "$PRODUCT_PIN"
python3 -B tools/workspace.py resume build/private-run/product --pin "$PRODUCT_PIN" --through browser
```

Verification checks inventories and pins back to the core, compares the constrained source export with the current working files, and repeats the two-tree output comparison. A checkout with different source content can fail even if its Git revision matches. Keep the original runner with the checkout for review.

Commands write separate `logs/*.jsonl` start and finish records with captured output in `logs/*.log`. If a process is killed, the last entry may have only a start record. A failed stage has no usable receipt. Preserve the failed directory. Resume from the last completed stage using its **previously saved** pin. For example, after a failed tests stage run the following command.

```sh
python3 -B tools/workspace.py resume build/private-run/measure --pin "$MEASURE_PIN"
```

A retry writes into a fresh sibling such as `tests-2`. If the core failed or a required source changed, use a new build root. A verified earlier stage can be reused only while its inputs match. Never obtain a replacement pin by hashing a suspect receipt.

## Interpretation

Repeatability applies to the deterministic study outputs and the two archive builds within the same run. Native measurements, capacity probes, paths, logs and complete workspace pins may vary. This pipeline cannot qualify hardware transfer, establish market performance or grant release rights. The private archive is a review artifact. Follow the [remaining evidence gates](../docs/remediation/REMAINING_TASKS.md) before making research claims.

## Monitor and cross-check

Inspect progress from a second terminal, including partial writes and failed attempts.

```sh
python3 -B tools/workspace_status.py build/private-run
```

An unfinished command may still be running. This view reads the step ledgers and never treats a receipt as proof of success. Use the pinned verification command for that.

The product workflow already compares both clean study trees. For additional browser model checks against the **second** native build, use the following optional commands. Keep the core pin and the new crosscheck pin separately. The output directory must be a fresh sibling named `crosscheck` or, for retries, `crosscheck-2` and so on.

```sh
python3 -B tools/workspace_crosscheck.py build/private-run/core build/private-run/crosscheck --pin "$CORE_PIN"
python3 -B tools/workspace_crosscheck.py build/private-run/core build/private-run/crosscheck --pin "$CORE_PIN" --verify-pin "$CROSSCHECK_PIN"
```

This independently regenerates the five bundled sessions in a new folder and requires exact equality with the website fixture. It runs the browser model checks for replay, rivals, placements, calendar, sensitivity, shifts, latency and visibility with the other build. Run this outside the native measurement interval to avoid adding load. The check reads the sealed core and writes only to its new folder. It does not rerun native measurement or open a browser.

## Check an older snapshot

After a source change, use a separately saved receipt pin to check the archived stage and every predecessor in place.

```sh
python3 -B tools/workspace.py verify-archive build/private-run/browser --pin "$BROWSER_PIN"
```

This read-only command checks the stage inventories, source export, both clean build records and their deterministic comparison. It never executes the archived programs. It does not check the archived application against the current checkout, and cannot authorize a resume. Use `verify` for a current-source comparison. Use a fresh build for a new source revision.

The product stage still waits for the complete test suite. The test stage can now run up to three independent groups at once after native measurement finishes. Each has its own log and uses distinct output paths. Failure of any group prevents packaging.

## Compare two instrumentation builds

Use [the comparison runner](probe_comparison.py) only with trusted local synthetic builds. Keep the compiler, options and host fixed. Both build directories need the same `replay_rows` and `native_clock_probe` bytes and different `native_probe_matrix` binaries. Use an otherwise idle machine. Keep the output paths private. From the checkout root run the following commands with the project environment active.

```sh
python3 -B tools/probe_comparison.py build/probe-run "$OLD_BUILD" "$NEW_BUILD" build/probe-run/comparison.json --launch
python3 -B tools/probe_comparison.py build/probe-run "$OLD_BUILD" "$NEW_BUILD" build/probe-run/rechecked.json --pin "$ATTEMPT_PIN"
cmp build/probe-run/comparison.json build/probe-run/rechecked.json
```

Save the digest printed beside `attempts` as `ATTEMPT_PIN` before the second command. A fresh run records the driver identities and launch sequence before measuring. It runs the original and candidate in AB then BA order. Each launch covers both schedules and both placements, book and null consumers, paced and unpaced work, and off, sampled and full probes. A launch failure prevents publication of a summary. Retain the directory and use a fresh path for a retry. If any comparison has incomplete trials, the report retains its failure and suppresses the aggregate.

The review checks both pinned schedules per launch, independently rebuilds diagnostics from the raw rows, and rejects duplicated measurement streams, differing workload digests, references or trial orders. Each change is candidate capacity divided by original capacity minus one for the same instrumentation mode. The median across cells is descriptive. The cells share a machine and generated inputs. The formal repeat workflow remains separate and compares each instrumented mode with its own probes-off baseline. An improvement between builds cannot override a failed within-build gate.

## Profile a generated replay

The measurement stage runs the profiler after the original cooldown experiment. The Hardware page contains the current build's trials. To collect a separate private profile from an existing Release tree, run these commands from the checkout root with the study environment active.

```sh
python3 -B tools/replay_cost.py "$BUILD" build/profile-run
python3 -B tools/replay_cost.py "$BUILD" build/profile-run --verify-pin "$PROFILE_PIN"
```

Retain the final printed digest separately as `PROFILE_PIN`. Use a fresh directory. For paired development comparisons, add `--baseline "$BASELINE_BUILD"` to both commands. Use the same compiler, flags, profiler, platform and fixture across the builds. The runner pins both programs, checks the executable path in every command record, and alternates the first build for each setting across blocks. Only compare trusted programs. Verification rechecks the original paths. If the analysis script changed, `--recorded-driver` accepts the original script as data for a pinned review. It never runs that script.

Each invocation starts a new process with two workers and four initialized books. Equal-sized add and delete sequences restore their initial state. Inputs contain 65,536 or 524,288 jobs. The generator skips every 32nd source ordinal. Sampling selects ordinals divisible by 16, so the observed fraction differs from one in 16 jobs. Each mode runs a warmup and five measured trials. Five trials support descriptive summaries only. Do not extrapolate these results to real sessions. Any failed launch blocks the summary while retaining attempts.

The timed call starts after fixture generation and ends before terminal book checks. Setup includes routing, allocation and thread readiness. Run and join includes worker drain. The merge gathers the worker records in original order. Audit checks the dispatch and service clocks. Other covers the remainder of the call including cleanup. Buffer bytes are vector capacities. Process peak RSS includes the generated input, books, queues and other process allocations. These measures overlap.

### Compare matching trials

When both builds were run in one paired profile, use the same program directories, the profile directory and its independently retained receipt digest. Run these two commands with a fresh output path.

```sh
python3 -B tools/replay_pairs.py "$BUILD" build/profile-run build/paired-changes.json --baseline "$BASELINE_BUILD" --pin "$PROFILE_PIN"
python3 -B tools/replay_pairs.py "$BUILD" build/profile-run build/paired-changes.json --baseline "$BASELINE_BUILD" --pin "$PROFILE_PIN" --check
```

The second command reconstructs the comparison and checks every output byte. Supply the same `--recorded-driver` to both commands when reviewing an older driver. Each setting lists which build ran first, followed by five signed differences in block order. A negative difference means the current build used less time or memory. Both warmups are verified and excluded. A missing peak RSS in either arm leaves the corresponding difference blank in the form of JSON null and suppresses that metric's summary.

The median of matched differences can differ from the difference of the two build medians. The minimum and maximum show the observed spread. They are descriptive and do not express confidence limits. Buffer capacity sums the four timing vectors. Post-drain time runs from the last worker drain through thread join. Other time is the part of the outer call outside the five profiled phases. Drain and post-drain split the run-and-join phase. Do not add them again when computing wall time.

## Recheck the finished product

For a workspace built with replay profiling, use the product or browser receipt and the digest saved at the end of that stage. The following example assumes the original browser stage succeeded.

```sh
python3 -B tools/verify_product.py build/private-run/browser --pin "$BROWSER_PIN"
```

This read-only command checks the workspace chain against the current checkout, verifies the profiling ledger and compares the measured reports with the copies in the app. It rebuilds the full and portable pages in memory and requires byte equality. It verifies the portable archive against its digest and repeated ZIP, checks the private release flag and matches every source and paper file with the validated core. It also checks for common user directory, local file URL and private key markers. This narrow scan cannot establish that every possible sensitive value is absent. Review distribution rights and contents independently before any release.

A product pin verifies through packaging. A browser pin additionally verifies the stored browser run. This command never opens the browser or runs any code from the result directory. Use the archive command for earlier snapshots with different sources.

### Check maximum profile size and failed writes

On the supported 64-bit Clang and GNU layouts, run this optional check against trusted local executables. It runs the programs in the supplied build directories. Use the recorded core path for your workspace.

```sh
python3 -B tools/check_profile_limits.py build/private-run/core/first/tree/build build/private-run/core/second/tree/build
```

Each build runs all six settings at 1,048,576 jobs, then exercises a read-only output descriptor in every mode and checks four invalid size arguments. The byte checks assume 16-byte worker records and 56-byte output rows. The check intentionally flags a different ABI or allocation layout for review. Scheduling under test load is uncontrolled. Do not use these launches to estimate performance.

## Compare worker history

The measurement stage runs the doubled warm-up diagnostic after the cooldown and replay-cost profile. To run just this diagnostic, use a trusted Release build with `native_probe_matrix` and `native_clock_probe` and a fresh owner-only directory. Run from the repository root.

```sh
umask 077
python3 -B tools/warmup.py "$BUILD" build/prefix-check
python3 -B tools/warmup.py "$BUILD" build/prefix-check --verify-pin "$PREFIX_PIN"
python3 -B -m unittest discover -s tools -p test_warmup.py
```

Keep the final digest from the first command as `PREFIX_PIN`. The pinned review checks the generated inputs, executable identities, command records and timing rows before reconstructing the report. The source and executable paths need to match the original run. Leave failed directories intact. Use a new directory if a launch needs to be repeated. The [native window notes](../docs/native_replay_window.md#compare-physical-warm-up-lengths) give the workload, checks, clock sensitivity and limitations.

The Hardware panel imports the combined hardware envelope from the full workspace. The standalone diagnostic report is a component of that envelope. Use `tools/verify_product.py` with the workspace pin for a full reconstruction from the raw logs. Browser validation checks report consistency and cannot authenticate the measurement host. The portable ZIP omits all observed hardware timing data.

## Reconstruct the queue timeline

Each new product stage embeds a private timeline from the verified measurement stage. A second run is optional. Select an existing compatible warm-up directory and its previously recorded receipt pin before reviewing results. Both runs must use the same trusted build, inputs and planned order. Repeated receipts and reused timing streams are rejected. Run the following from the repository root with the original paths. Preserve prior workspace directories.

```sh
umask 077
python3 -B tools/workspace.py resume "$MEASURE" --pin "$MEASURE_PIN" \
    --reference "$REFERENCE" --reference-pin "$REFERENCE_PIN" --through product
python3 -B tools/workspace.py resume "$PRODUCT" --pin "$PRODUCT_PIN" --through browser
python3 -B tools/verify_product.py "$BROWSER" --pin "$BROWSER_PIN" --reference "$REFERENCE"
```

Use the printed stage paths and pins, including retry suffixes. Pass the reference options when creating a new product. The last command reads the reference pin from the product receipt and rechecks the original logs at the supplied path. For a single run omit all reference options. Archive-only verification checks stored identities without regenerating pages. The [viewer guide](../website/README.md#follow-warm-up-jobs-through-the-queue) describes the controls.

For a separate one-run export set `BUILD` to the original native build directory and `PREFIX_PIN` to the receipt pin for its warm-up run. Use a fresh private output file. To compare the result in place, repeat the first command with `--check`.

```sh
python3 -B tools/boundary_review.py "$BUILD" "$MEASURE/warmup" build/timeline.json --pin "$PREFIX_PIN"
node website/check_boundary.cjs build/timeline.json
python3 -B -m unittest discover -s tools -p 'test_boundary*.py'
```

## Verify an exported pair

Retain the payload SHA-256 printed by the timeline exporter or stored in the verified product receipt under `details.boundary`. This differs from the receipt pin and the digest of the JSON wrapper. Export from the [timeline](../website/README.md#follow-warm-up-jobs-through-the-queue) and check the original bytes before opening or resaving in a spreadsheet. For aligned, packed, pair 1 at measurement start, run

```sh
python3 -B tools/check_boundary_csv.py "$PRODUCT/boundary.json" "$CSV" \
    --pin "$TIMELINE_PIN" --workload aligned --placement packed --pair 1 --cursor-ns 0
```

Use `aligned`, `staggered` or `edge` and `packed` or `split`. Pair 0 is unscored. Enter signed integer nanoseconds without separators. The checker reconstructs each source ordinal, owner, timing row and phase in Python, including failure placeholders. It requires exact CSV bytes and prints the data row count and CSV digest. This check assumes a previously verified timeline. Use full product verification above to reconcile the timeline against native measurements.

## Local synthetic CI

Use the [build prerequisites](#start-a-fresh-build) and start in the repository root. This entry point requires two distinct compiler families, typically Clang and GNU. Chromium and Playwright are optional for this command. All inputs are local, and the command has no upload, installation or publishing step. It creates new directories with owner-only access. Keep the entire output private because build logs and receipts can identify local paths.

### Build and verify from scratch

```sh
umask 077
mkdir -p build
python3 -B tools/private_ci.py run build/local-check
```

Use an unused directory on every attempt. To choose explicit executables, append `--compilers clang++ g++-16`. The last line of a successful run is the outer receipt SHA-256. Save this value separately as `CI_PIN`. The earlier core receipt identifies just the native build. A valid run needs a successful exit and the final pin. Recheck with the same checkout and paths.

```sh
python3 -B tools/private_ci.py verify build/local-check --pin "$CI_PIN"
```

The command builds the restricted synthetic source in two separate trees. It checks each registered CTest name against a passing test, checks nonempty Python suites and compares the deterministic study files. It runs the checkout tooling suite, regenerates the replay samples, tests the second compiler's replay against the website and checks the visibility grid. The standalone HTML includes generated sessions. The basic run does not launch a browser or create a new measurement study.

| Result | Interpretation |
| --- | --- |
| `TickTangle.html` | Self-contained replay app without measured host reports. |
| `REPORT.md`, `summary.json` | Readable and machine-readable summaries. Hardware transfer and release remain withheld. |
| `junit.xml` | Passing CTest cases and grouped software checks. Python suites count as groups. Retained browser checks are labeled separately. |
| `logs/`, `crosscheck/`, `core/` | Tool commands, second-compiler checks and, for a fresh build, both clean trees with raw execution logs. |
| `receipt.json` | Inventories of results, inputs and linked receipts. The independent pin is required to trust this inventory. |
| `failure.json` | Diagnostic for a caught failure. An abrupt stop can leave only the started step and a partial log. |

A failed command exits nonzero. Preserve its directory and use a new path for another attempt. An interrupted directory can contain partial files, including reports. Treat these as unverified until the outer receipt validates. Never accept JUnit output by itself as proof of completion. No hardware or market conclusion follows from successful CI.

### Reproduce an existing browser-tested product

Set `BROWSER` to the previous workspace's completed browser stage, including any retry suffix. Use its previously saved receipt pin. For a paired timeline pass the original second warm-up directory. Omit `--reference` in both commands for a single-run timeline.

```sh
python3 -B tools/private_ci.py run build/product-check \
  --browser "$BROWSER" --browser-pin "$BROWSER_PIN" --reference "$REFERENCE"
python3 -B tools/private_ci.py verify build/product-check --pin "$CI_PIN" \
  --browser "$BROWSER" --reference "$REFERENCE"
```

Use the new product-check pin for the second command. To reuse a separate clean core, add `--core "$CORE" --core-pin "$CORE_PIN"` to the run and `--core "$CORE"` to verification. This skips compilation and rechecks the saved build inventories and test logs. The reproduction core must be distinct from the original product's core. Reusing the original would compare the study with itself.

The extended check reconstructs the two earlier HTML pages and archive contents, verifies the original browser commands and log digests, and compares the new study and visibility files with the original. It regenerates the trial exports with the website code. A separate Python implementation checks every digest and row count for each workload, placement and pair at −1, 0 and +1 ns. A paired run also covers the original single-run view. Hardware checks use the original lag and overhead limits. The summary records the number of failed cells separately from CI status.

Verification reconstructs the reports, CSV expectations and pages from the original evidence. It checks saved browser and build records without relaunching recorded commands. To exercise Chromium on a modified page, run a new workspace browser stage first. A changed checkout requires fresh applicable evidence.
