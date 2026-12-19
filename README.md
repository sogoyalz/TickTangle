# TickTangle

[Desktop replay v1.0](desktop/README.md) · [Local user guide](desktop/product34/README.md)

When two instruments share a worker, an update to one can delay the other until its displayed price has already changed. TickTangle asks how often this happens in a FIFO model and whether a static assignment learned from earlier sessions can reduce it.

[Engineering status through Phase 24](docs/PROJECT_STATUS.md) covers implemented features, verification, remaining work and all 64 original requirements.

## Open the replay workspace

The [private control center](tools/CONTROL_CENTER.md) watches local downloads, verifies compressed sessions and shows replay progress, resource samples and previous attempts. On macOS, start it with [WatchDownloads.command](tools/WatchDownloads.command).

Open [the local website](website/index.html) in a browser. Choose a synthetic session, step through ITCH messages, inspect the live book and compare shared and isolated worker queues. Select a recoverable miss to trace the jobs behind the delay. For a single offline HTML file, run `python3 -B website/bundle.py` and open `build/TickTangle.html`. See [the walkthrough and limits](website/README.md) for local imports, exports and verification.

For a private local CI run, use `python3 -B tools/private_ci.py run build/local-check` in a [prepared environment](tools/WORKSPACE.md#start-a-fresh-build). This builds with two compiler families, runs the synthetic checks, and writes a standalone app, JUnit results and a verifiable receipt to a fresh directory. See the [CI guide](tools/WORKSPACE.md#local-synthetic-ci) for replaying the checks against an earlier product.

To rebuild the full offline app, native measurements, reproducible studies and private review ZIP from scratch, follow the [local infrastructure guide](tools/WORKSPACE.md). It includes one-command builds, verification and recovery.

Choose **Simulation → Compare quote rules** to [inspect a tied timestamp](website/README.md#compare-quote-rules). Follow a quote from its first stable price through the last update, then see how adding displayed size changes the next deadline. The seven generated examples run separately from the current replay.

Open **Interference → FIFO editor** to [test which rivals can rescue a quote](website/README.md#compare-rival-removals). F3 and F15 use the same queue. Change the deadline by one microsecond and see why either rival can be sufficient in one case while both must be removed in the other.

Try **Placement → Try paired bursts**. Choose **CPU** as the reference and **Co-burst** as the assignment. Open **Changed quotes** to inspect a rescue or harm in **Interference**, remove competing symbols, and jump back to the original book. The comparison uses two generated sessions and runs entirely in the browser.

Choose **Placement → Multi-day** to fit on two generated sessions and evaluate three later sessions. Select a date in the paired outcomes table to trace a changed quote back to its worker queue. The [calendar walkthrough](website/README.md#multi-day-placement) also explains how to freeze and verify a calendar of authorized local files.

On the same calendar, choose **Run 99 shifts** to [test whether burst timing matters](website/README.md#test-burst-alignment). Compare the original assignments with rotated training sessions. Check how much the result changes when you leave out each replay date.

Choose **Try p99 bursts** on that calendar to [inspect a latency percentile](website/README.md#inspect-a-latency-percentile). Select a bar to see the original message, compare its queue delays under both placements and follow eligible quotes into the interference profiler.

On that calendar, choose **Try three periods → Run sensitivity checks**. Compare CPU and hash with fixed maps across seven service costs, then inspect the one-worker and four-worker controls. [Trace a harm](website/README.md#cpu-and-hash-sensitivity-checks) from the daily counts to the queue that delayed the quote.

The **Native** and **Study** tabs open verified synthetic reports from the local C++ and Python runners. Generate a private bundle, measurement ledgers and reproducible study tables with the [native replay and paired study workflow](website/README.md#native-replay-and-paired-study).

The **Hardware** and **Handoff** tabs show the synthetic repeat gates, ten FIFO examples, and the private reproduction inventory. The [handoff workflow](website/README.md#hardware-review-and-private-handoff) also builds a pinned portable source and report package.

## Run the public example

From the repository root, run the standard-library demo with Python 3.

```sh
python3 -B pilot/demo.py
```

The target A publishes a bid and ask after its last update. The next price change is the deadline. For each job compute **finish = max(arrival, previous finish) + cost**. Use one clock for the shared worker and a separate clock per symbol for isolation. Equality at the deadline counts as expired.

|Synthetic case|Shared finish|Own finish|Deadline|What to check|
|---|---:|---:|---:|---|
|Audit, ns|28|24|26|B arrives first at 20. Its four ns move A past the deadline.|
|F2, µs|9|2|6|B occupies 0–8. A arrives at 1 and needs one more unit.|
|F3, µs|7|2|5|B and C each take three units. Removing either yields 4 and rescues the same quote.|
|F4, µs|9|9|6|A's own prior work causes intrinsic expiration.|
|F7, µs|7|4|6|B delays the preceding A update. The last A inherits that wait.|
|F15, µs|7|2|4|One removal finishes exactly at 4. Removing both finishes at 2.|

The demo prints every interval. F3 and F15 show why adding single-rival rescue counts can overstate or understate the effect of isolation. These are invented service times.

## Build and test

Use C++20, CMake 3.21+, zlib, threads, Python 3.10+ with NumPy, h5py and SQLite 3.25+ window functions, and a timezone database for Warsaw. The local checks also ran with Python 3.9.6. Set PYTHON to an interpreter with those modules installed.

```sh
PYTHON=$(command -v python3)
cmake -S . -B build/release -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE="$PYTHON"
cmake --build build/release -j 4
ctest --test-dir build/release --output-on-failure
"$PYTHON" -B -m unittest discover -s pilot
"$PYTHON" -B -m unittest discover -s python/oracle
```

[Public replay walkthrough](docs/profiler_mvp.md) · [Record layout](docs/replay_receipt.md) · [Placement](docs/placement_baselines.md) · [Interview notes](docs/interview.md)

The [initialized book check](docs/synthetic_rehearsal.md#initialized-order-book-comparison) compares each displayed update against a Python scan of every live order and price level in the affected instrument. The test suite generates its own sessions.

Run the [two-day pilot](docs/synthetic_rehearsal.md#two-day-development-pilot) to freeze three placements on one generated session and compare them on the next. The report includes worker utilization, paired rescues and harms by interval, and single-rival replays. Linked verification rebuilds the outputs from both pinned development receipts with separate scalar FIFO clocks.

The [larger synthetic rehearsal](docs/synthetic_rehearsal.md#checking-the-full-comparison) checks known rescues and harms across all nine worker and cost settings. It also exercises the top-100 cutoff, new instruments, timing tails and block omissions.

Open the [Warsaw replay](website/README.md#warsaw-replay) to inspect daily effects, worker assignments and individual quote deadlines offline. Run the [Warsaw three-map rehearsal](docs/remediation/WARSAW_GUIDE.md#rehearse-all-three-maps-offline) to compare stable hash, CPU balancing and interference-aware assignments on generated order tables. It also tests repeated sessions, zero exposure and an independent search of all training partitions.

Build a [private manuscript](docs/report/README.md) from pinned study receipts. The offline checks reconstruct each paired comparison, reproduce the figures and test the deadline boundaries.

See [synthetic study reproduction and native measurement checks](docs/synthetic_rehearsal.md) for the eight-session rehearsal, source inventory and timing controls.

## How it works

1. The gzip reader validates length-prefixed ITCH messages. Daily directory entries bind stock locates to padded names. The book tracks order IDs and aggregated price levels.
2. Eligible two-sided price changes form versions. At a tied timestamp the final update is the barrier. Halts and invalid states break episodes. A version without a later successor in the same episode is censored.
3. Full-session replay advances shared and isolated clocks on every supported update. The offline scorer compares both finishes with each successor. Counterfactual replay removes rivals from the busy period while keeping retained arrivals fixed.
4. The placement fitter uses training dates only. The [frozen model study](docs/analysis_protocol_v1.md) compares CPU-balanced and stable-hash owners. The study runner pairs identical versions, records rescues and harms, and withholds a three-day result if a day fails. The Warsaw route has separate inputs, tie rules and locks.
5. The native engine routes initialized books through single-producer, single-consumer rings. [Clock, backlog and pace checks](docs/native_development_gate.md) qualify measured trials separately. The synthetic lifecycle benchmark checks held-back mixes against a fixed 20% error threshold. Timing varies with host load.

## Evidence and limits

The executable examples and CTest fixtures establish model mechanics. Previously explored Warsaw sessions support reproducibility checks only. No prospective three-map win, validated Nasdaq result, measured market service cost, trading benefit or production readiness is claimed. The original eight-session study awaits authorized inputs and a full-scale resource rehearsal. Keep data, maps and reconstructible receipts under ignored private directories. Check rights before releasing derived results.

## Design and research references

The following documents include proposals and conditional milestones. The frozen protocol takes precedence for the reduced comparison.

|Read when you need…|Document|
|---|---|
|A go/no-go decision, review disagreements and the interview question|[00 · Executive summary](00_EXECUTIVE_SUMMARY.md)|
|Markets, queues, CPU concepts and prerequisite depth|[01 · Learning guide](01_LEARNING_GUIDE.md)|
|Competition, novelty limits and source quality|[02 · Literature review](02_LITERATURE_REVIEW.md)|
|The exact definition of a missed price version|[03 · Research formulation](03_RESEARCH_FORMULATION.md)|
|Sample links, checks, clocks, rights and disk planning|[04 · Dataset guide](04_DATASET_GUIDE.md)|
|What might disprove the premise cheaply|[05 · Phase Zero](05_PHASE_ZERO.md)|
|Components, boundaries, schemas and diagrams|[06 · System architecture](06_SYSTEM_ARCHITECTURE.md)|
|Which tools to learn and which to defer|[07 · Technology stack](07_TECHNOLOGY_STACK.md)|
|Raw ITCH, visible orders and invariants|[08 · Order book](08_ORDER_BOOK_DESIGN.md)|
|Arrival pacing, memory visibility and measurement gates|[09 · Replay and concurrency](09_REPLAY_AND_CONCURRENCY.md)|
|Counterfactual receipts and double-counting traps|[10 · Interference profiler](10_INTERFERENCE_PROFILER.md)|
|Six static assignment policies and costs|[11 · Placement](11_PLACEMENT_ALGORITHMS.md)|
|What gets frozen, evaluated and reported|[12 · Experiment matrix](12_EXPERIMENTAL_DESIGN.md)|
|MacBook limits and the TTU route|[13 · Hardware guide](13_HARDWARE_GUIDE.md)|
|Proposed folders, standards and CI|[14 · Repository structure](14_REPOSITORY_STRUCTURE.md)|
|Hand-checkable expectations and test gates|[15 · Testing strategy](15_TESTING_STRATEGY.md)|
|Risks, fallback routes and features to cut|[16 · Risk register](16_RISK_REGISTER.md)|
|Report, demo and honest interview templates|[17 · Presentation plan](17_RESEARCH_REPORT_PLAN.md)|
|Milestones, decisions and time budget|[Project plan](PROJECT_PLAN.md)|
|64 individually scoped work items|[Task checklist](TASKS.md)|
|Primary sources, dates and evidence limitations|[References](REFERENCES.md)|

**Reading rule:** modeled arrival ≠ captured arrival ≠ your machine's observed finish. A modeled miss is not a lost trade. Use [the scope hierarchy](16_RISK_REGISTER.md) whenever a new feature competes with reproducibility.
