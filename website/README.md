# TickTangle workspace

Open [index.html](index.html) in a modern browser, or run `python3 -B website/bundle.py` from the repository root and open `build/TickTangle.html`. The second option packages the workspace into one offline file. No installation, data provider or web server is needed for playback.

To rebuild the full offline app, native measurements, reproducible studies and private review ZIP from scratch, follow the [local infrastructure guide](../tools/WORKSPACE.md). It includes one-command builds, verification and recovery.

## Explore the session dashboard

Choose **Dashboard** or open [the session dashboard](index.html#dashboard). Replay remains the start page. The dashboard covers the entire loaded session regardless of the playback position. Its outcomes follow the last applied simulation settings.

- Switch the activity chart between book updates, recoverable misses and intrinsic misses. Misses are grouped by the time the quote was created. Use the arrow keys on a bar or the slider on a small screen. Replay opens the first matching message in that interval.
- Select an outcome to inspect its simulation rows. Worker load counts updates assigned to each worker. The instrument table shows maximum added delay across all updates for each symbol, in nanoseconds.
- Search or rank instruments and jump to their first missed quote or first update. Save summary exports local JSON with all symbols and intervals, including filtered-out rows. Keep exports from private sessions private.
- Verify with `node website/check_dashboard.cjs`. With Playwright installed, run `node website/check_dashboard_browser.cjs website/index.html build/TickTangle.html` after bundling.

## Try a queue experiment

1. Choose **Queue burst** from the session menu. Press Space to play or pause, drag the waveform to seek, and use the arrow keys for a single message. The generated examples begin 100 seconds into a 140-second session. Restart returns to the first message.
2. In **Replay**, switch between AAPL, MSFT and NVDA. Select a bid or ask level, then an order ID. **Feed inspector** shows messages for that order within its symbol. A number prefixed with `#` searches only IDs. An unprefixed number also matches a source ordinal. Select a row to see the wire bytes or jump to the resulting book.
3. Open **Simulation** with two workers and 300 ns per displayed update. Choose **Recoverable** under outcomes and select a quote. Compare the lifetime with each latency. Inspect the preceding jobs, including completed jobs whose delays can carry forward. Select a competing instrument to remove its updates within this busy period. Individual removals can overlap.
4. Choose four workers in the comparison. The three generated instruments now have separate queues. Intrinsic misses remain possible at the same cost. The table filter applies to individual quote rows while the summary always covers the entire session.
5. Use the download button to save an uncompressed framed stream, book snapshot or simulation JSON. The binary round-trips through **Import session**. Browser JSON uses its own viewer-v1 schema and is separate from research receipts.

## Compare quote rules

Open **Simulation → Compare quote rules** or [Quote visibility](index.html#visibility). Each run uses one generated book stream and one FIFO schedule. All three rules observe the same jobs in wire order. The comparison has its own controls and leaves the current replay and its settings untouched.

| Rule | When a version begins | Publication job |
| --- | --- | --- |
| Last update | The final best bid or ask price differs from the prior settled pair. | Last valid book job for the symbol at that timestamp. |
| First stable price | Same versions and next arrival times as Last update. | First job in the final uninterrupted run of that price pair within the timestamp. |
| Price + size | A best price or total displayed quantity at either best level differs. | Last valid book job for the symbol at that timestamp. |

A timestamp group belongs to one symbol in one uninterrupted valid trading episode. Its first observation establishes the baseline. A boundary tied to a group discards its unsettled changes. An earlier pending version without a later successor is censored. Every job still consumes service. The first stable price is established by looking back after the group completes. A live observer cannot know at the first update that the remaining updates will preserve that price.

1. In **Tied updates**, leave two workers and 1,000 ns per job. Job 12 sets the final bid. Four NVDA jobs on the same worker precede AAPL’s depth update at job 17. The primary shared finish is 6,000 ns after arrival and the isolated finish is 2,000 ns. The next price arrives after 4,000 ns. Isolation would rescue the primary version. The first stable price finished at 1,000 ns. Choose four workers to put the rival on a separate queue.
2. Follow the arrow to job 18. Its price lasts 26,000 ns. Job 19 changes quantity at the best bid after 6,000 ns, shortening the price + size deadline. The stable-price link to job 24 follows a price that appeared at job 22, changed again and returned. Job 25 ends the group at exactly the next deadline under the default settings. Equality counts as a miss.
3. Filter by **Price returned** to see a same-time change that is undone. **Interrupted** shows the group discarded at a tied halt. Choose **F16 · Size only** for a bid quantity falling from 10 to 7 and an ask quantity rising from 10 to 20. The price-only denominator is zero, so the rate is blank. Price + size has one eligible version and one censored version.
4. Select **Queue burst** at two workers and 300 ns. Under **Which outcomes changed?**, choose a count to inspect the matching groups. The comparison joins versions by symbol and settled group. “No version” identifies an additional size-only observation. “Censored” identifies an existing observation with no eligible successor under that rule. Compare rates with their denominators because adding size changes the eligible set.

**Save comparison** writes a generated-session identity, service assumption, worker count, every group, barrier and successor, censor reasons, timing and outcome counts. **Verify comparison** reconstructs the same scenario and checks the entire file byte for byte. It leaves the active result intact on mismatch. The viewer accepts only built-in examples in this comparison.

### Rebuild the visibility tables

From the checkout root, use a fresh private output directory and a recent Node.js runtime with Web Crypto. No external data is needed.

```sh
node website/visibility_matrix.cjs create build/visibility-run
node website/visibility_matrix.cjs verify build/visibility-run
node website/check_visibility.cjs
```

The [matrix runner](visibility_matrix.cjs) covers seven generated books, one, two, four and eight workers, and costs of 50, 300, 500, 1,000 and 2,000 ns. Worker ownership is stock locate modulo worker count. The runner verifies that each rule keeps its version identities across settings and that intrinsic misses are invariant to worker count at a fixed cost. A failed setting withholds the tables and records the attempted settings in `failed.json`. A file error returns a nonzero status. Keep any incomplete directory separate and choose a new name when retrying.

* `summary.csv` gives the 420 setting and rule combinations. An empty recoverable rate means there was no eligible exposure.
* `transitions.csv` gives nonempty cells for each alternate rule against Last update, including newly created and censored versions.
* `manifest.json` records the input, source, group membership, report and output digests. Each report digest covers the matching browser export. The verifier regenerates the results before checking all files. Local digests cannot authenticate a source.

For a native cross-check, build `order_book_trace` and `replay_rows` in the same build directory. Run `python3 -B website/check_visibility.py build/dev build/visibility-run` with the actual build directory as the first argument. The independent [Python scan](check_visibility.py) groups native book snapshots and joins them to native job clocks. Only the primary rule has native version labels. Run `node website/check_visibility_matrix.cjs build/visibility-challenges` with another fresh folder for the rejection cases.

This implements the generated [X11 diagnostic](../docs/design/12_EXPERIMENTAL_DESIGN.md). The [frozen comparison](../docs/analysis_protocol_v1.md) retains its price-only rule and final group barrier. No alternate rule or historical outcome is promoted.

## Compare rival removals

Open **Interference → FIFO editor** or the [rival comparison](index.html#rivals). The editor starts on F3. **Handoff → Open FIFO editor** carries over the selected example and removals.

1. The final row, marked **T**, sets the target symbol. Enter nonnegative whole-number arrivals in feed order, positive whole-number service times and a deadline later than the target arrival. Ties use row order. **Add earlier job** inserts a row immediately before the target. Select **Run queue** after an edit. Changing the time unit reinterprets all fields in that unit.
2. In F3, B and C each need 3 µs, starting at time 0 in that order. A arrives at 1 and needs 1 µs. With both rivals, A finishes at 7. On its own, A finishes at 2. Removing either rival leaves a finish of 4, before the deadline at 5. Both solo interventions rescue the same quote. The number of rescued quotes is one.
3. Set the deadline to 4 and run again, or choose F15. A finish at 4 expires. Select both B and C to reach 2. A minimal removal set is one that stops rescuing the quote if any of its members returns. F3 has two such sets. F15 has one, containing both rivals. A quote that expires in isolation cannot be rescued by removing rival work.
4. Select a row under **Removal combinations** to see its timeline. The dashed line marks the deadline. **Selected FIFO ledger** shows starts, waits and finishes. The timeline draws only the target block above 96 jobs and the ledger lists the last 96 retained jobs. Computation always uses the complete input.
5. Under **Who contributed to the delay?**, compare removing one rival with adding rivals back to the isolated queue. Alphabetical and reverse order refer to the order in which whole symbols rejoin the model. The retained jobs always keep their original feed order. In F3 the first restored symbol adds 2 µs and the second adds 3 µs. Each averages 2.5 µs across both orders, splitting the 5 µs total. This allocation describes modeled delay. It does not assign fault for observed market activity.

**Compare all removals** in the interference profiler starts with the selected quote's complete busy period. These rows are read-only. Times are offsets in ns from the busy period start. The tool checks the original finish, isolated finish and every single removal against the profiler. Choose **Apply to profiler** to carry the selected set back to that same quote. The profiler checks the resulting time saving and rescue flag before applying it. A calendar or percentile trace keeps its placement and quote identity.

### Computation and private files

The synthetic editor allows at most 24 jobs. Both modes allow up to ten rivals and four million job visits, calculated as the number of input jobs times the number of subsets. Larger comparisons are declined in full. The profiler still supports manually selected removals. See the [intervention specification](../docs/design/10_INTERFERENCE_PROFILER.md) for the assumptions behind replay from a worker idle boundary.

The [calculation](rivals.js) caches one finish per subset. With k rivals, a particular set of j rivals precedes the next symbol in j! × (k − j − 1)! orders. The calculation uses integer weights to average over all k! orders. Both ordered sums and the exact mean allocations must reconcile with the shared finish minus the isolated finish. The display may round. The export keeps each numerator and the common denominator as decimal strings. Each bit in the removal mask corresponds to the same position in the sorted rival list, starting at the least significant bit.

**Save comparison** writes the input jobs, deadline, selected mask and complete result to JSON. **Verify & load** reconstructs the result and compares its bytes. For an exercise, verification uses the saved inputs. For a replay, first open **Compare all removals** on the original quote. Verification also uses the active source digest, original message IDs, current placement, worker and cost. Keep files private because they include symbols and order timing. Successful recomputation cannot authenticate a provider or establish that an exercise was created by a particular person.

## Follow a changed quote

1. Select **Placement → Try paired bursts**. The example trains on **Burst training** and replays **Paired bursts**. Each has a different synthetic stream. Short add/delete bursts align AAPL and NVDA while MSFT has separate bursts. This is a constructed workload for checking the mechanics.
2. Leave two workers, 300 ns service and 100 µs buckets. Compare the seven assignments against **Stable hash**, then select **CPU** as the reference. Both comparisons have already been computed. Switching references leaves all worker assignments unchanged.
3. Select **Co-burst → Changed quotes → Harms only**. Open a quote to inspect the particular worker and its preceding jobs. A harm means the reference finished in time and the selected method missed. A rescue is the reverse. Positive time saved means the selected method finished earlier.
4. In **Interference**, the dashed line marks the next price change. The bars show durations since arrival. Change the selected competitors to remove them jointly and replay the complete busy period. The total remaining work at arrival equals queue wait. A completed job can still have delayed another symbol. A combination of removals can rescue a quote even when no single removal does.
5. **Export evidence** saves the current barrier, timings, source hashes, earlier jobs, selected rivals and modeled result. **Show in replay** returns to the book at that ordinal. **Simulation** switches back to the ordinary locate-modulo model. Selecting a placement changes the profiler only.
6. Under **Placement**, choose **Export comparison**. To reproduce it, select the same sessions and parameters, then use **Verify export**. Verification recomputes the maps, sparse objectives and paired replays and compares every exported byte. Any mismatch clears the comparison. Use **Save failed attempt** before changing settings to keep the local error record.

## Multi-day placement

Open [Placement calendar](index.html#calendar) directly or choose **Placement → Multi-day**. The initial example uses two training and three evaluation sessions. The fixture dates express order only. They carry no claim of historical or unseen exposure.

* Select **Session order and frozen settings** to inspect the schedule, message counts and calendar SHA-256. Select **Edit setup** to change the training split, worker count or fixed service cost. Editing clears the active comparison. **Freeze calendar** checks all scheduled inputs and binds their identities. **Run all dates** then evaluates only the later sessions.
* Switch the candidate and reference without refitting. Positive net rescues favor the candidate. The equal-day rate averages daily net rescues per 10,000 eligible versions. The pooled rate divides total net rescues by total eligible versions before scaling. The sensitivity table shows all six aligned settings and a separate rotated training control against the chosen reference.
* Select a date under **Paired outcomes**. Filter by outcome and select a job number to open the candidate queue in **Interference**. This replaces the current replay session. **Back to calendar** keeps the comparison. A trace export includes the training map pin, calendar pin, date and selected reference.
* **Save results** writes the setup, identities, frozen maps, daily counts, change counts by instrument and summaries. It omits raw messages and local filenames. Keep it private. **Verify export** recomputes the result using the currently selected sessions and settings and compares every byte. The source files must still be available. A comparison digest alone cannot authenticate them.

### Authorized local files

Choose **2–8 files** together. Supply their dates or check the YYYY-MM-DD labels taken from filenames. Sort them chronologically and choose 1–5 earlier training sessions, leaving at least one later evaluation session. The existing per-file limits apply, plus 100,000 messages across the calendar. The inputs stay in browser memory. Select **Try five sessions** to replace the calendar inputs with the generated examples. Close the page to clear the entire workspace.

The browser checks for repeated raw streams and repeated relative workloads across the split and within either group. Each training session has its own bucket space relative to market open. Counts and work add across training dates. Peak demand is the maximum single bucket across those dates. New evaluation symbols use stable hash. Scores use the same eligible versions in every arm. An invalid date, duplicate session, changed input or day with no eligible versions withholds the aggregate. **Save failed attempts** downloads a tab-local ledger of failed calendars retained until reload. It keeps dates, identities where available and failure reasons. Keep any required evidence before closing the page.

This small development exercise has no automatic method selection, significance test or promotion step. The [frozen study](../docs/analysis_protocol_v1.md) has its own calendar, data permissions and verification process.

### Test burst alignment

Open **Placement → Multi-day → Run 99 shifts**. The comparison always uses CPU as the reference, 100 µs buckets aligned to the open, and the worker count and service cost on the frozen calendar. The placement selectors above it control the other calendar views. There is no choice of winning bucket size or seed.

1. Compare the aligned gain with the shifted 95th percentile. Gain is the average of the daily net rescues per 10,000 eligible quotes against CPU. A positive value means fewer recoverable misses. Each date gets equal weight. The 95th smallest of the 99 control gains is the threshold. A tie does not exceed it. A gain above this threshold can still be negative.
2. Open **How much does each date matter?** to inspect the aligned daily ledger. Each omission removes the same date from all 100 fits and recomputes both statistics using the remaining dates and unchanged assignments. The full comparison stays visible. A single replay date has no omission result.
3. Choose any **Shift** or **Aligned** under **Inspect**. The bars count training buckets with work from at least two symbols, regardless of worker. The tables show where the training symbols were assigned and which quote outcomes changed on each replay date. Choose a date and a job to inspect its FIFO queue. The selected trial travels with trace and rival exports, even when another trial has the same worker map.
4. Open **All training fits** to see each objective and assignment number. A zero overload penalty can occur for several different assignments. The **Distinct costs** column records whether any placement step had unequal incremental penalties across workers. The UI numbers maps from one. The JSON uses zero-based array indices.

With the generated five sessions, the aligned training workload has 141 shared buckets. All 99 shifts assign the same workers as CPU, so their gains are zero. Aligned co-burst moves NVDA from worker 1 to worker 0. The last generated date accounts for 1,758 of 1,769 net rescues. Removing it reduces the equal-day gain from 1,254.70 to 13.04 per 10,000. The exercise illustrates sensitivity to the constructed input. There are only three replay dates and one distinct shifted assignment.

**Save shifts** stores the input identities, settings, assignment tables, trial indices, daily counts and summaries. Use **Verify shifts** on the same calendar to rebuild every fit and compare bytes. The viewer keeps the current result if verification fails. Invalid session reads withhold the summary and are included in failed attempts. Keep these files private. A matching export provides no independent proof of origin.

The [calculation](shifts.js) uses one continuous PCG64 stream seeded with 1729. For each trial, in symbol, date and five-minute block order, a draw selects a whole-bucket circular offset for each occupied block. Rejection before modulo avoids a biased final range. Every symbol keeps its own work and peak in each block. The first shift reproduces the single rotated control in the calendar. Every map is fitted before scoring these controls. Only identical assignment tables reuse a replay, and all 99 trials count toward the percentile. Day weights and rank comparisons use exact integer arithmetic before display rounding.

This is an exploratory viewer check of [X4](../docs/design/12_EXPERIMENTAL_DESIGN.md). The [Python development route](../docs/placement_baselines.md#development-sensitivity-and-shifted-training-control) separately selects settings and uses its own random stream. The calendar has already been inspected. A shift is neither a new session nor a test of significance. The check leaves the [frozen study](../docs/analysis_protocol_v1.md) unchanged.

### Inspect a latency percentile

Choose **Placement → Multi-day → Try p99 bursts**. Two generated training dates determine the maps. Each of the three generated evaluation dates has 192 bursts of 64 bid replacements, three two-sided books and one halt and resume. The first price change after a break must have a valid successor before it can be scored. The example contains book updates without trade prints. It exercises queue timing with a fixed 300 ns assumption. The dates and arrival patterns are illustrative.

1. Under **Latency by percentile**, select a purple candidate bar or a blue reference bar. The receipt compares **the same message** under both placements. The table lists queue wait, latency, delay beyond isolated processing and the quote outcome. The last six earlier jobs are shown when available. The wait calculation includes the complete busy period.
2. Select **Inspect interference** for an eligible quote. The trace includes the percentile, rank and source ordinal. Moving to another quote clears that label. **Back to calendar** retains the comparison. An ordinary job or censored version has no eligible deadline to inspect.
3. Switch between **Eligible quotes** and **All jobs**. A job group is a worker busy period. An arrival at the previous finish starts a new one. Quote groups are distinct continuous chains of versions with an observable successor. Worker queues continue across quote episode boundaries.
4. Select **Queue wait**, **Latency** or **Extra delay**. Wait ends at service start. Latency includes service. Extra delay compares the shared finish with that instrument's isolated finish. Each distribution is sorted independently within the date and placement. Ties use original message order. Changing a placement clears the timing panel. Choose **Compare timings** to compute the newly selected pair, including on a completed calendar of authorized local files.
5. **Save timings** and **Verify timings** use the same dates, original inputs, placements and settings. Verification replays the dates and compares every JSON byte. A changed date withholds the aggregate. **Export CSV** is available for complete runs. Blank timing and ordinal cells include a withholding reason. The exports contain identities and counts, so keep them private.

For a percentile expressed as a fraction p, use the one-based rank ceil(p × N). A median requires a nonempty population. Tails also require at least two groups and at least 100 observations above the rank. The date range uses the smallest and largest daily values only if every date qualifies. It is descriptive. The browser's 50,000-message limit rules out qualifying p99.9 and p99.99, which require at least 100,000 and 1,000,000 observations respectively.

For the first generated date, p99 uses rank 12,161 of 12,283 eligible quotes. The CPU example is job 3,657. A 6,270 ns wait plus 300 ns service gives 6,570 ns. Stable hash takes 12,270 ns on that exact job. The isolated latency is 870 ns and the lifetime is 270 ns, so the job expires under both maps. The hash p99 is 12,711 ns at a different job, 7,761. This example shows why a lower percentile alone cannot establish a quote rescue.

### CPU and hash sensitivity checks

In **Placement → Multi-day**, choose **Try three periods**, then **Run sensitivity checks**. The example adds two three-hour idle gaps to each of the five generated streams and renames one instrument. On the final date that rival has a new symbol and gets a stable hash assignment. These gaps exercise early, middle and late reporting and can lengthen quote lifetimes substantially. They do not model a typical trading day.

* The chart shows the equal-day change in recoverable misses per 10,000 eligible quotes. Positive favors CPU. At 300 ns and two workers the example has 579 rescues and 651 harms among 13,073 eligible quotes. The pooled change is 10,000 × (579 − 651) / 13,073, about −55.08. Averaging the three daily rates gives −57.47. A zero effect can mean both methods missed many of the same quotes.
* Expand **Daily counts for every setting** and choose the first date in the 375 ns rows. Filter for **Harm**, choose a job and inspect the CPU queue. Use **Save trace** to keep the cost, worker count, source identity, assignments and configuration digests. **Back to calendar** returns to the same checks. The caption above the quote list identifies the selected setting. The other calendar tables still describe the original two-worker run at 300 ns.
* **Time of day and block stability** groups the base run by barrier arrival in ET. Open queues and successor deadlines carry across period edges. Omission ranges use only the already scored observations. Removing the last nonempty block of a day would change the date set, so those cases appear separately. The short **Try five sessions** example only has early exposure. A dash indicates that a rate or range is unavailable.
* **Target instruments and competing jobs** keeps the target deadlines fixed while adding competitors. The pilot target list stays fixed. Top 100 uses descending training work with alphabetical ties. The final workload includes every job. The viewer checks that adding work cannot improve a given target job's finish under the same placement. **Instrument exposure and useful lifetime** includes small symbols, missing dates, extra queue delay and time lost before the deadline.

These checks require a completed calendar with two workers and a 300 ns assumption. They always compare CPU with stable hash. The seven cost rows keep both maps fixed. The 600 and 1,000 ns rows are overload diagnostics. The one-worker and four-worker rows use the same training features and a 300 ns assumption. All assignments are bound before the diagnostic replay. One worker must produce identical finish times on every job. The checks reject barriers outside 09:30–16:00 ET and withhold the aggregate if any date or setting fails.

**Save checks** creates a separate private JSON file. Use **Verify checks** on the same calendar to recompute and compare the complete file. The saved records include dates, symbols, settings, assignments, counts, source digests and any failures. Keep them private. The verification requires the original inputs and cannot establish their provenance. A configuration digest alone does not verify results. These exploratory replays carry no study decision or significance test.

## Training and interpretation

Single replay fits one training session. Multi-day fits up to five. On an imported session, choose a distinct earlier authorized file and supply both dates. Dates are owner declarations. The viewer checks ordering and disallows identical decompressed bytes or an identical relative schedule of symbol, type and arrival. It cannot certify provenance or establish unseen status. Results are exploratory. Keep exported JSON and source data private.

The lock binds training identities, parameters, assignment tables, CPU training objective and sensitivity controls with SHA-256 before replay. Stable hashing uses seed 1729 and XNAS, with a fallback for unseen symbols. Random placement uses the fixed PCG64 sequence over sorted symbols. The uniform service assumption makes count and CPU packing equivalent. Individual peaks can overstate simultaneous work. Co-burst minimizes incremental squared excess over the bucket duration. Squared load includes subcapacity work. Neither proxy guarantees lower queue delay.

All placements use the same complete replay and retain the same isolated finish and successor for each quote. Net equals rescues minus harms. The profiler counts expiration at equality and reports how many shared or isolated finishes lie inside the selected inclusive band. This user-selected band is a diagnostic, without a measured clock uncertainty claim.

The sensitivity grid shows 10, 100 and 1,000 µs bins with zero and half-width offsets from market open. One additional deterministic PCG64 rotation within each symbol and five-minute training block checks alignment. The viewer displays all settings. It does not select a winning setting. The separate [research workflow](../docs/placement_baselines.md) uses its own repeated shifts, multi-session fitting, lock formats and authorization gates.

## Supported scope

| Phase | Viewer functionality | Limits |
|---|---|---|
| P1 | Length-prefixed ITCH 5.0 frame reader, 22 layouts, session registry, control and displayed-update checks, search and wire bytes | One complete session with start/end of messages and regular market open/close. Some administrative records show header information only. |
| P2 | Displayed order identities and quantities, aggregate depth, reversible stepping, price-pair versions, ties, halts, cross boundaries and censoring | No matching or simulated fills. Price chart groups E, printable C and P reports by exchange time. It omits empty buckets and does not revise volumes for later trade breaks. |
| P3 | Full-session FIFO clocks, fixed service, locate modulo workers, isolated-symbol comparison, offline deadline scoring and per-quote queue details | One constant modeled cost from 1 to 1,000,000 ns per update. Filters never remove workload from the run. Equality with the deadline is late. |
| P4 | Matched shared and isolated timing, deadline bands, work ahead, joint rival removal and per-quote evidence | Censored versions have no observable deadline. Removal gains may overlap. |
| P5 | Seven training-only assignments, paired FIFO outcomes, reference switching, sensitivity grid and reproducible exports | Development diagnostics only. No test-session tuning or winner selection. |

The browser uses a separate [JavaScript implementation](engine.js) checked against the C++ executables. Timestamp reversals fail validation. All built-in sessions are generated. They do not calibrate empirical service time or demonstrate a historical benefit. The worker comparison is a diagnostic, independent of the frozen research protocol.

Local imports accept raw or gzip-compressed framed bytes. Limits are 3 MiB each for compressed and inflated data, 50,000 messages, and 1,024 instruments. Use the native tools for larger files. The viewer does not authenticate providers or permissions. Only import authorized material. No backend, tracking, remote resources or persistent browser storage are used. Keep downloads private. The bundle contains the generated examples and application code only.

## Verification

From the repository root, build the [native executables](../README.md#build-and-test) first. Substitute your build directory if needed.

```sh
python3 -B website/check_recovery.py
python3 -B website/check_samples.py build/release/replay_rows
node website/check_engine.cjs build/release
node website/check_lab.cjs
python3 -B website/check_rivals.py
node website/check_rivals.cjs build/release
node website/check_calendar.cjs
node website/check_sensitivity.cjs
node website/check_timing.cjs
python3 -B website/check_timing.py build/release/replay_rows
python3 -B website/check_sensitivity.py build/release/replay_rows
python3 -B website/check_calendar.py build/release/replay_rows
python3 -B website/check_lab.py build/release/replay_rows
python3 -B website/bundle.py
node website/check_browser.cjs
node website/check_rivals_browser.cjs website/index.html build/TickTangle.html
node website/check_timing_browser.cjs website/index.html build/TickTangle.html
node website/check_calendar_browser.cjs website/index.html build/TickTangle.html
```

The engine check requires Node.js and Python 3. It compares every live order and price level at each mutation in both directions, then compares timing rows, versions, outcomes and sampled queue evidence. It also replays 100 existing integration histories with halts and auctions and checks all ten invalid edits per history. A generated 50,000-frame session spans 1,024 symbols. The check compares native timing and book state at both limits. Browser tests reject excessive symbol, frame, compressed and inflated sizes while keeping that session open. The lab check uses the project Python environment with NumPy. It compares assignments and objectives with the Python implementations, then verifies paired per-quote changes under both references against native replay. The sensitivity test replays all nine settings in C++ and compares the paired counts, timing sums, period and block ledgers, nested workloads and omission ranges against the Python analysis. The timing check uses validated native receipts, the study quantiles and direct SQL ordering by duration and ordinal. The rival tests check generated queues against an exhaustive Python calculation and compare the browser with native busy periods and single removals. The last four checks optionally use an installed Playwright package and Chromium to test both HTML entry points. They reject external HTTP requests and exercise controls, malformed imports, downloads and responsive layouts. To regenerate the five synthetic inputs, run `python3 -B website/make_samples.py` before bundling.

Generate the timing example in a new private directory from the repository root. Use the same Node installation as the tests. The CSV uses integer nanoseconds. The JSON can be verified in the **Try p99 bursts** view.

```sh
umask 077
out=$(mktemp -d) || exit 1
node website/check_timing.cjs --timings > "$out/timings.json" &&
node website/check_timing.cjs --csv > "$out/timings.csv" &&
printf '%s\n' "$out"
```

## Native replay and paired study

Open the **Native** and **Study** tabs in the offline workspace. A bundle built with evidence opens both reports directly. The source website also accepts a JSON export and the SHA-256 printed by its local exporter.

Run the complete synthetic workflow from the checkout with the project Python environment and a Release build.

```sh
umask 077
python3 -B website/rehearse_evidence.py build/release build/evidence-run
```

Use a fresh output directory. Open its `TickTangle.html` in a browser. The same folder records each runner exit and payload pin in `attempts.json`, along with logs and the native and study evidence. The workspace runs offline. The HTML contains projected reports and generated replay samples. Raw archives and receipt rows stay outside it.

To recover a stopped run, use the original build, interpreter, checkout and private folder.

```sh
python3 -B website/rehearse_evidence.py build/release build/evidence-run --resume
```

The coordinator records each launch before it starts in `journal.json`. Recovery checks the source and program hashes, earlier complete result trees, logs and exports. Completed stages stay intact, including a native result that withheld qualification. An interrupted or failed stage runs from its beginning in a new folder such as `study-002`. Its earlier attempt stays available. A diagnostic export has a `.diagnostic.json` suffix. The latest attempt summary is in `attempts.json`. A second resume verifies a completed bundle without repeating measurements.

A running process can still hold the lock after its coordinator exits. Let it finish before trying again. Changed evidence, a changed configuration or an older run without a journal requires retaining that folder and using a new one. Local checksums detect accidental changes. They cannot authenticate a journal rewritten together with its hashes. This POSIX runner supports process interruption recovery. It makes no guarantee about disk failure or power loss.

**Native** shows aligned and staggered workloads measured by the local C++ runner. Filter the trial ledger by pacing, consumer and probe mode or inspect failed trials. Warmups appear separately. Compare completed counts, paced producer lag, unpaced capacity and the clock band around paired deadline outcomes. A withheld gate preserves diagnostic measurements and reasons. The host results describe synthetic workloads.

**Study** shows CPU versus stable hash over the frozen calendar and settings on generated sessions. The daily ledger preserves eligible and censored exposure, intrinsic misses, rescues and harms. The page displays equal-day and exposure-weighted improvements, primary decision criteria, cost and worker sensitivities, nested workloads, block omissions and qualified latency tails. Choose a setting and a date to inspect timing and block detail. If a study attempt fails, the viewer displays attempt status and withholds the aggregate.

To load existing synthetic work, run `python3 -B website/evidence.py native --help` or `python3 -B website/evidence.py study --help`. Native exports reconcile raw timings against pinned reports and rebuild the clock-band diagnostics. Complete study exports verify both pinned folders and rebuild the paired ledger from receipts. Keep the printed payload hash for the local import. The optional bundle command accepts `--native` and `--study` with these exports. Use `node website/check_evidence.cjs OUTPUT_FOLDER OUTPUT_FOLDER/TickTangle.html` for the browser check, where OUTPUT_FOLDER contains both JSON exports.

Market acceptance requires independently authorized archives and the original protocol. The study tab serves synthetic evidence. Native qualification depends on the measured host and its gates.

## Hardware review and private handoff

**Hardware** compares a synthetic baseline with the repeat on the same host. Select a workload and launch to inspect the gate census, failed trials, measured and modeled pair effects, lag changes, and finish residuals. The preflight records CPU and operating-system details. Its development-only decision leaves exclusive cores and counter access unverified. The repeat runner records the wait before its launch. This elapsed interval provides no temperature or competing-process measurements. Controlled hardware transfer remains withheld.

Use the [native repeat procedure](../docs/synthetic_rehearsal.md#repeat-the-synthetic-native-comparison) with the original aligned and staggered report pins. Then run `python3 -B website/handoff.py hardware --help` to project the host and repeat results. The exporter reconstructs both schedules from the raw timing logs and uses the original attempt and preflight pins.

**Handoff** includes ten interactive model examples covering the audit case, F1 through F8 and F15. Select F3 to see how either single-rival removal rescues the same version. In F15 the deadline is earlier, so both removals are necessary. F4 shows a late finish caused by work for the same symbol. The six original demo cases also run in `pilot/demo.py`.

For the manuscript and the clean builds, use the [report procedure](../docs/report/README.md) and the [offline reproduction procedure](../docs/synthetic_rehearsal.md). The portfolio exporter re-runs the manuscript verifier, checks both independent output directories against the same source pin, and compares deterministic outputs. Pass `--additional-review FOLDER PIN` once per extra build. Every additional receipt is compared with the first, including its source manifest and all 103 deterministic outputs. The Handoff view displays the compiler, platform, Python version, suite counts and receipt digests. A second compiler or a Linux VM on the same machine still counts as self-review. Run `python3 -B website/handoff.py portfolio --help` for the pinned inputs.

The local HTML can include the two added reports through `website/bundle.py --hardware HARDWARE_JSON --portfolio PORTFOLIO_JSON` along with the Native and Study options. The export SHA-256 also works with the report import on each tab.

### Portable evidence bundle

`python3 -B website/private_bundle.py create --help` shows the arguments for a fresh ZIP. Use the pristine source export, generated manuscript, verified study and portfolio exports. Verify the returned SHA-256 with `python3 -B website/private_bundle.py verify ARCHIVE --pin SHA256`. Inside the ZIP, open `TickTangle.html` to see the synthetic study, manuscript inventory and examples. The standalone source tree includes its own manifest and build instructions. Native measurements and receipt rows are kept in their original private folders. The package inventory binds every member. The ZIP is for private local use and its manifest records that release authorization is pending.

## Warsaw replay

Open **Warsaw** in the [offline viewer](index.html#warsaw). This exercise uses five generated instruments with three frozen assignments per worker count. The fixture contains generated arrival offsets and owner maps. The browser computes the queues, deadlines, paired transitions and rates locally. The calendar labels have no historical interpretation. This tab runs independently of the session in Replay.

1. Start with **Interference vs Hash**, two workers, 300 ns and A → Z priority. The left method is the candidate. The equal-day rate gives every date one vote. The pooled rate gives every eligible version one vote. Check why their signs can differ by comparing the daily exposure and net columns.
2. Select a date bar and filter **Outcome** to **Harm** or **Rescue**. Compare the two latencies with **Lifetime**. Equality counts as late. If isolated service also misses, placement cannot rescue the quote. The filters change only the visible rows.
3. Switch to one worker. All maps must produce identical finishes. Try four workers and switch the tie order. Selecting a cost in the sensitivity table keeps the training maps fixed. The 72 combinations reuse the same five generated evaluation dates.
4. Change **Calendar** to repeat a training day, repeat an evaluation day or remove exposure on one date. All five dates remain listed. The estimate is withheld. This fixture uses clock arrays as identities because the job and deadline layout is fixed. The separate research runner binds full projections and source identities.
5. **Save replay** downloads the entire comparison for the selected setting, including the three finishes for each scored quote. Failed calendars export only setup and status information. **Verify replay** compares the saved bytes with a new calculation on the built-in fixture. A mismatch preserves the current view. This establishes reproducibility for this fixture only.

To reproduce from generated inputs, start with a fresh output directory and a build containing `warsaw_quote_replay`. Run from the project root with the project Python environment.

```sh
umask 077
python3 -B website/make_warsaw.py build/release/warsaw_quote_replay build/warsaw-view
cmp website/warsaw-fixture.js build/warsaw-view/warsaw-fixture.js
node website/check_warsaw.cjs build/warsaw-view
node website/check_warsaw_browser.cjs website/index.html build/TickTangle.html
```

The first command runs the generated native study and scalar checks in a fresh folder. The Node check compares the browser calculations with the resulting instrument and date ledgers. The optional browser check uses installed Playwright and Chromium with external requests blocked.

## Private package checks

The creator rebuilds the tables and figures from the embedded study and checks their bytes against the manuscript. Both creation and verification check the permitted source paths, study source digests, frozen configuration, daily attempts, paired arithmetic, handoff summary and release flags. Keep the original ZIP digest separately from the ZIP. The verifier uses the checkout’s synthetic inventory and study validation code. For older source versions keep the corresponding verifier and source list.

To exercise inconsistent payloads, use `python3 -B website/check_private_bundle.py SOURCE PAPER STUDY_JSON PORTFOLIO_JSON` with generated inputs and their original manifests. The checks include recomputed checksums on modified exports and source inventories. Authorship, operating permission and independent review still require separate evidence.

## Inspect probe overhead

Open **Hardware** in a full local build. Select an aligned or staggered schedule, then choose a placement and consumer in **Probe cost by launch**. Both panels use the same throughput scale. Off disables per-job timestamps, 1 in 16 selects source ordinals divisible by 16, and Full records all four clock readings per job. Each change compares median unpaced jobs per second with probes off in that same launch. A positive change above the absolute tolerance also fails. The lag check uses paced trials and a strict 25,000 ns upper limit.

The null consumer drains the same queues without applying book updates. Use it to inspect dispatch and instrumentation costs. Scheduling and clock resolution can also affect results. A failed trial withholds rates for that cell. The table and CSV retain all 16 cells across schedules, placements, launches and consumers. The CSV gives capacity in jobs per second, changes as fractions and lag in nanoseconds. Each row includes the SHA-256 of its hardware payload. Keep it private.

The viewer recomputes gate outcomes from the supplied rates, checks the trial inventory and rejects contradictory reports. Use the original pinned raw data for scientific verification. All displayed timing is synthetic development evidence and hardware transfer stays withheld.

## Inspect the complete replay call

In the full offline build, open **Hardware → Replay cost**. Choose the job count, consumer and instrumentation level. The default view selects the actual measured run with the middle wall time. Change **Run** to inspect any of the five measurements or the excluded warmup. The stacked bar divides that one call into setup, the planned lead, execution through thread join, timestamp merging, validation and the remaining call time.

Compare **Off**, **Sampled** and **Full** in the table underneath. Each column shows its own median. Adding those medians can produce a different number from the selected trial's total. The lookup uses a bitmap and prefix count per 64 jobs. The worker column counts private pairs of start and finish timestamps. Indexes link sampled rows to source jobs. Output counts the final timing records.

Use **Export 72 trials** to save nanoseconds, byte counts, block numbers, sample counts and digests for this synthetic profile. Block zero is the warmup. Peak resident memory can be unavailable. A blank value is never a zero measurement. Use the [profile verifier](../tools/WORKSPACE.md#profile-a-generated-replay) for the complete local evidence. Older hardware exports without profiles remain readable. The portable ZIP excludes host measurements.

## Inspect the warm-up boundary

In the full private app, choose **Hardware → Was the queue clear when measurement began?** Pick **Aligned**, **Staggered** or **Last burst at −1 ns**. Switch between packed and split workers. Select any numbered cell to inspect both histories for the same pair. The **Unscored** option displays the startup runs.

Each row replays the same measured updates after either 2 ms or 4 ms of generated history. The paired grid shows whether all earlier jobs finished before measurement. **Clear** requires both workers to finish by the early edge of the clock band. **Busy** means unfinished work survives even at the late edge. **Near** marks cases that can change with this clock adjustment. Invalid trials keep a place in the grid and cannot earn a clear result.

The worker breakdown shows the last prior finish relative to measurement start. **Unissued** counts jobs the producer had yet to attempt. It is part of the observed unfinished total. Model carry is time at a fixed 300 ns per update. To see why a longer history can still leave work unfinished, select **Last burst at −1 ns**. With packed workers, the last burst gives worker 0 a modeled 66 × 300 − 1 = 19,799 ns of carry. Splitting the workload gives both workers 42 × 300 − 1 = 12,599 ns. The recorded worker finish can differ from those model values.

**Export 132 trials** writes a CSV with one row per worker, including startup trials. A positive margin means the worker finished early. Blank worker metrics mean the trial failed. There are three workloads, two placements, eleven pairs per placement and two histories per pair. These generated comparisons are separate from the native capacity and historical evidence gates.

## Follow warm-up jobs through the queue

In a full private build, choose **Hardware → Inspect queue timeline**. The route is `#boundary`. The source page and portable copy open this route without host clocks. To inspect an export there, choose **Open verified export**, enter the payload SHA-256 retained from the exporter and load the matching `boundary.json`. Keep the file and any exported clocks private.

1. Select the workload, placement and pair. The first ten scored pairs appear in the grid. **Unscored** shows the startup pair. If there is a reference run, click its numbered cell to select that run. The grid always summarizes measurement start.
2. Compare the 2 ms and 4 ms bars. The instant marked zero is the start of measurement in each trial. Use the arrows to visit adjacent event times, clock-band edges and zero. The slider selects individual nanoseconds. **Measurement start** returns to zero.
3. Select a bar for counts by worker. Filter by stage and worker to inspect source ordinals and all five timestamps. **Export pair** saves every warm-up row for both lengths and every displayed run at the cursor, regardless of filters or page number. A failed trial gets one status row with empty job fields.
4. Use the [independent CSV check](../tools/WORKSPACE.md#verify-an-exported-pair) with the intended selection to catch accidental changes or a different export.

A due time moves a job from **Not due** to **Awaiting dispatch**. The first producer attempt starts **Preparing**. The pre-publication timestamp starts **Handoff**, which includes publication and the wait for a worker. **In service** starts with the worker and ends at **Finished**. A transition exactly at the cursor has occurred. Pending means due and unfinished. For example, a job due at −1 ns and first attempted at +2 ns is awaiting dispatch at zero.

Only warm-up jobs appear, even when their finishes extend into the measurement interval. Handoff cannot identify exact queue occupancy, time spent descheduled or a hardware cause. Pair numbers identify repeat order. Each trial has its own time origin. These local measurements use full probes and generated inputs.

### Import recovery and offline builds

A rejected import leaves the active replay available. Switching sessions cancels a pending import. If a gzip file fails, check its decompressed size and integrity before retrying. The ordinary import limit is 3 MiB after decompression. The larger checkpoint format is reserved for embedded replay windows.

From the repository root, run the following checks. The last command requires Playwright with Chromium.

```sh
node website/check_window.cjs
node website/check_reliability.cjs
python3 -B website/check_bundle_failures.py
node website/check_import_recovery.cjs website/index.html
```

The bundler writes and flushes a temporary file beside the destination before replacing it. A failed write leaves the previous app available.

### Touch and browser compatibility

On small screens the playback buttons have 44 px tap targets. At 500 px and below the clock and event counter share a separate line. Keyboard users can see the focused timeline.

With Playwright and the corresponding engines installed locally, run these checks from the repository root. They open local files and reject external requests. Pass the path to a standalone demo as a second argument after website/index.html to check both versions.

```sh
for engine in chromium webkit; do
  for check in touch_browser import_recovery dashboard_browser browser; do
    TICKTANGLE_BROWSER="$engine" node "website/check_$check.cjs" website/index.html || exit 1
  done
done
```

These four checks default to Chromium. The touch test simulates taps at widths from 320 to 760 CSS pixels. It does not reproduce a physical phone, mobile operating system or browser chrome.

### Revisit a replay position

In Market replay or Feed inspector, press **G** or select **Go to** beside the clock. Opening the dialog pauses playback.

- Enter a one-based message number such as `5310` or `#5310`. This counts every message in the current session or clip, independent of feed filters.
- For session time, enter `HH:MM:SS` with an optional fractional part of up to nine digits. The book includes every message up to and including that time. If messages share a timestamp, use the message number to stop partway through them.
- Select **Save this position** to keep the clock, message number and instrument together. Select a bookmark to return or use × to remove it. Up to 12 positions stay in memory until a session loads successfully or the page reloads. Bookmarks are excluded from exports.

Run `node website/check_positions_browser.cjs website/index.html` with the same local browser setup as the touch checks.

### Review a burst on repeat

In Market replay or Feed inspector press **L**, or use **Go to / Loop → Loop messages**. Set first and last message numbers by typing, choosing a bookmark or using the current position. The default range starts at the current message when possible and includes up to 20 messages. Choose **Start loop**.

- The range includes both endpoints. The green timeline marker shows the time span. Select the range label to edit it.
- The loop advances one message at a time, even when several messages share a timestamp. At 1× the target is four messages per second. Faster settings are limited by rendering speed. The replay clock continues to show recorded session time.
- Pause to inspect the book. Previous and Next wrap around the endpoints. Restart returns to the first selected message. Feed filters only affect which rows appear.
- **End loop** pauses at the current message. Seeking outside the range or loading a new session also clears the loop. Press Play after exiting to resume ordinary time-based replay.
- A loop changes playback only. Dashboard totals and exports still cover the entire loaded session or clip.

Run `node website/check_loop_browser.cjs website/index.html` with the local browser setup above.
