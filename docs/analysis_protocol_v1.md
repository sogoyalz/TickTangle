# Phase 7 analysis protocol v1

Frozen December 14, 2026 (America/Chicago), before Phase 7 market outcome
replay. The annotated `analysis-protocol-v1` tag binds this text and its
SHA-256 to the repository revision. The replay and placement code at freeze
is `5a4fa0fa3c79a8c1219f2b17b853c914a4e30986`. This protocol governs Phase 7
where the [proposed experiment matrix](design/12_EXPERIMENTAL_DESIGN.md) differs.

## Scope and assignment

The primary comparison is **CPU-balanced placement versus stable hash** on
the deterministic Nasdaq TotalView-ITCH exchange-clock model. This is the
reduced route from the [project plan](design/PROJECT_PLAN.md). The placement lock
and the [native gate](native_development_gate.md) have synthetic evidence.
The optimizer promotion gate still needs market development data. Co-burst
promotion, random and peak contrasts, receiver-clock and
hardware comparisons, price-plus-size labels and alternate visibility
barriers are outside this freeze. The volume map serves as an equivalence
check because the service cost is constant across all job types.

| Setting | Frozen choice |
|---|---|
| Training and development | December 8–12, 2025 inclusive. December 8–9 are pilot inputs and December 10–12 are development inputs. Fit CPU once on all five full-session development-side receipts after verification. |
| Held-out sessions | December 16, 17 and 18, 2025, in that order. Use the corresponding complete Nasdaq archives from the [data guide](design/04_DATASET_GUIDE.md). |
| Workload | All supported displayed-book jobs (`A F E C X D U`) for every instrument in the session directory. Retain premarket and postmarket jobs for state and accounting. |
| Clock and capacity | Exchange timestamps in integer ns, 1×, original wire order for ties, whole-session logically unbounded FIFO, two workers. Reject timestamp inversions. |
| Modeled cost | **300 ns for every supported job**, from the [pilot comparison setting](design/05_PHASE_ZERO.md). This is an assumption pending market calibration. |
| Control | Stable hash, with worker `unsigned_big_endian(SHA256("1729:XNAS:<symbol>")[0:8]) mod 2`. |
| CPU assignment | Sum the fixed service work over the five development-side days for each symbol. Sort by decreasing work and then symbol. Assign in order to the worker minimizing assigned work, assigned symbol count, then worker ID. |
| Identity and fallback | Right-trim directory padding to obtain the exact XNAS symbol key. Resolve daily locates within each session. Use the same stable hash for symbols absent from the CPU fit. Never refit or rebalance using the held-out directory. |

Both methods have fixed owners within a session. Use the baseline fitter
without `--co-burst`, seed 1729, a 100,000 ns reference bucket, and the
09:30 ET anchor of `34200000000000` ns since midnight. The bucket setting
does not enter either primary assignment. Save a cost file with 300 for all
seven types and verify volume and CPU produce identical maps.

## Eligible versions and masks

Score Nasdaq's best displayed **bid and ask price pair**, independent of
placement. Require regular-hours `S/Q` and `S/M` events and continuous
instrument trading status. The primary scored window is 09:30–16:00 ET,
half-open and identified by the barrier arrival. Restrict outcomes to valid
two-sided states with positive prices and bid strictly below ask. Include
every eligible instrument. Apply all supported updates to the book and
queue even when their observations are masked.

- At each distinct timestamp within an uninterrupted valid episode, collapse
  observations to the final pair and attach the last supported book update
  at that time as its barrier. A same-time return to the prior pair produces
  no version. The first valid group of an episode establishes its baseline.
  A later group must change at least one price to begin a version. A trailing
  depth update can set the barrier even though depth alone creates no version.
- End the episode at nontrading status, a Nasdaq operational halt, auction,
  missing side, zero price, locked or crossed book, or session boundary.
  Apply boundary records in wire order, including boundaries tied to updates.
  Censor a pending version without a strictly later successor in the same
  valid episode. A censored version contributes neither a miss nor a success.
- Archive truncation, missing regular-hours boundaries, unsupported state
  changes, unresolved feed integrity, or an unreconciled book or receipt
  invalidates the session. Log the reason and available source record details.
  Reject the whole paired comparison for that session if an arm fails.

Use `early` 09:30–10:00, `middle` 10:00–15:30, and `late` 15:30–16:00 ET
for descriptive strata. Split the completed ledger by barrier arrival. A
successor may sit in a later stratum if it is in the same valid episode.
Replay and book state carry across all stratum and diagnostic block edges.

## Endpoint and decision rule

Let `f` be the barrier's shared FIFO finish, `f0` its isolated FIFO finish
under the same arrivals and cost, and `n` the successor arrival. A finish at
exactly `n` is expired. For each eligible version record `E = [f >= n]`,
`I = [f0 >= n]` and `P = [f >= n and f0 < n]`. Require `E = I + P` and
`f >= f0`. The primary outcome is **isolation-recoverable misses per 10,000
eligible price versions**.

For each date, report `N`, `E`, `I`, `P`, censored and exclusion counts,
rescues (`P_hash=1, P_CPU=0`) and new harms (`P_hash=0, P_CPU=1`). Daily
improvement is `10000 * (rescues - new_harms) / N`. The primary estimate
is the arithmetic mean of the three daily improvements. Positive favors
CPU. Also report the pooled counts and rate, the daily range, and relative
reduction only where the corresponding hash baseline is positive. `N=0`
is unavailable. If a date is invalid, contaminated or unavailable, retain
its row and reason and withhold the three-date estimate and decision.
Any remaining daily results describe only their respective sessions.

Use the practical margins from the proposal for this reduced baseline
contrast. Require a mean improvement of at least 1 per 10,000, improvement
strictly above zero on at least two dates, and no date worse than −1 per
10,000. Among symbols with at least 10,000 pooled eligible versions, no
symbol may deteriorate by more than 5 per 10,000. Show each symbol's counts
and exposure, including smaller names and any symbols absent on a date.
If none meets the pooled threshold, fairness is unresolved and the full
practical pass is unavailable. These are descriptive model criteria.

Secondary outcomes include extra lost time `min(f-a,n-a) - min(f0-a,n-a)`
for barrier arrival `a`, and its sum divided by `sum(n-a)`. Report jobs and
scored barriers separately for queue and latency summaries. Use empirical
nearest-rank median, p95, p99, p99.9 and p99.99. Suppress a tail when fewer
than 100 observations are expected beyond the quantile or fewer than two
episodes contribute. Queue timing at the job level uses distinct busy
periods for that check. Give sample sizes and show the date-level range.
The three dates do not support a market-wide confidence interval.

## Prespecified diagnostics and sensitivities

- **Cost.** Keep both owner maps identical to the primary comparison. Run
  constant 225 and 375 ns (±25%) and the pilot brackets 50, 100, 600 and
  1,000 ns. Label the upper two as overload diagnostics. Report all attempted
  settings with `I`, `P`, daily and paired effects. Calibrated per-type or
  observed cost sequences require a separate protocol.
- **Workers.** Hold 300 ns and the full workload. Run W=1 and W=4 with
  separate assignments fit on the same five dates. Use the same hash rule
  modulo W. W=1 must agree across maps. A dedicated-clock oracle must have
  zero `P`. Freeze the sensitivity assignments with the primary fit.
- **Universe.** Use the pilot target list AAPL, MSFT, NVDA, TSLA, AMZN, INTC,
  CSCO, QQQ, SPY and IBM. Compare target-only service, top 100 training
  symbols by CPU work plus those targets, and all symbols on the same target
  outcomes. Break training rank ties by symbol. Use the two-worker primary
  owner assignments across these nested workloads. Filter service jobs only
  for this diagnostic, leaving the target version ledger and deadlines
  fixed. Report absent targets, exposure and the expected nondecreasing
  `P` for each fixed map as competitors are added. The current full-session
  receipt runner needs a verified filtered-job replay before this diagnostic
  can be run. If unavailable, mark it omitted.
- **Block stability.** Tabulate paired counts in contiguous 5-minute blocks
  within each stratum anchored at its start. Repeat with 1 and 15 minutes.
  Report the range of the primary estimate after omitting one nonempty
  block at a time if every date retains exposure. Use the already-scored
  ledgers. Neither block diagnostics nor other sensitivities can substitute
  for the primary decision. No bootstrap or significance test is planned.

## Release checks before held-out replay

1. Verify archive provenance and complete decoding on the development days.
   Check the actual boundaries and source identity for each session. Reconcile
   jobs and versions, exercise a complete development fit and join, and confirm
   resource use is feasible. A setup or scale failure leaves the affected
   analysis unavailable under this version.
2. Record the git revision and environment, exact development date and archive
   and receipt SHA-256 values, cost file, canonical fit and per-map owner
   digests, and the fixed target and top-100 keys. Freeze these inputs before
   generating held-out receipts. The checked-in
   [synthetic lock](../configs/placement.synthetic.lock.json) has file SHA-256
   `f0cc2360e93f33bd12730675bab255448acfff78052ff38bc7ce7f53589ede61` and
   validates the lock mechanics on fixtures. Market owner digests are pending
   the actual development fit.
3. For a held-out day, a receipt used to resolve the maps may supply only
   archive identity and directory fields to the resolver. Keep any scoring
   output sealed from the analyst until both arms and validation are ready.
   Use the approved archive hash, frozen assignments and declared cost.
   Verify mapped receipt schema v6, both receipt and resolved owner hashes,
   and each configuration against the manifest. Allow identical-input reruns
   to verify reproducibility. Preserve failed attempts and reasons.
4. Join by session date, archive digest, daily locate and barrier ordinal.
   Verify the exact same ordered job identity, type and arrival, the same
   directory keys, masks, quote prices, barriers and successor ordinals and
   times, and the same isolated timings. Require unique keys, exact paired
   coverage, balanced eligible and censored counts, and reconciled score
   totals. Owner differences may change shared timing and classifications
   that depend on it. A mismatch in any required invariant invalidates the day.
5. Publish only permitted aggregates and provenance. Keep input archives and
   reconstructible ledgers private. Preserve an invalid or missing date in the
   manifest. Any outcome inspected before the fit and protocol are frozen
   makes that date exploratory. Amendments require a new dated version with
   an explanation and disclosure of outcomes already seen.
