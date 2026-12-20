# 06 · Architecture: one trace, three different questions

**What state was correct?** A serial reference. **What would have happened under fixed costs?** A logical-clock simulator. **What actually happened on this computer?** A separately instrumented replay. Python assembles the study, never directs individual hot-path jobs. Scope and order are controlled by [the plan](../../PROJECT_PLAN.md).

```mermaid
flowchart LR
  Files[Private source + metadata] --> Check[Validate and decode]
  Check --> Trace[Canonical jobs in wire order]
  Trace --> Truth[Serial book and offline versions]
  Trace --> Features[Earlier days only]
  Features --> Map[Frozen owners]
  Trace --> Sim[Virtual FIFO clocks]
  Map --> Sim
  Trace --> Native[Optional timed native workers]
  Map --> Native
  Truth --> Join[Join by job ID offline]
  Sim --> Join
  Native --> Join
  Join --> Report[Separate model and machine tables]
```

```mermaid
sequenceDiagram
  participant D as Dispatcher
  participant Q as Worker ring
  participant W as Sole book writer
  participant A as Offline analyst
  D->>D: Wait for intended release, look up frozen owner
  D->>Q: Publish immutable job index
  Q->>W: Acquire next index in order
  W->>W: Apply delta and record finish
  W-->>A: Drain thread-local observations after run
  A->>A: Join reference deadline and verify state
```

## Boundary contracts

These are conceptual interfaces, not a mandate for twenty classes. Dependencies flow from the inputs column; preserve schema versions and reject unknown ones. Keep the MVP local and synchronous except the optional worker path. N = jobs, K = symbols, W = workers.

|Responsibility / minimum interface|Inputs → outputs and internal state|Budget / correctness failure|Acceptance test → possible extension|
|---|---|---|---|
|Acquire/validate `catalog`|Manual file + receipt → digest, inventory|O(bytes) streaming, reject mismatch|Truncated gzip → resumable acquisition|
|Decoder `next`|Bounded bytes → typed record or offset error|O(N), no unchecked access|Endian golden cases → packet adapter|
|Registry `resolve`|R, session, locate → dense key via daily table|O(1), no stale mappings|Reused locate next day → corporate-action map|
|Normalize `emit`|Record + registry → immutable job or counted control|One pass, no loss or implicit sort|Type totals → additional feed|
|Reference `apply`|Job → delta, book, top|Order IDs + levels, [invariants](08_ORDER_BOOK_DESIGN.md)|Independent oracle → checkpoints|
|Labels `observe`|Top snapshots + states → version IDs, exclusions|O(K) pending, no lookahead online|Tie/halts → size variants|
|Trace source `iterate`|Source or initialized chunk → ordered jobs|Bounded buffers, no gaps|Chunk equivalence → mapped files|
|Map `owner`|Frozen key table → worker index|O(1), exactly one owner|Unseen symbol → offline what-if maps|
|Simulator `advance`|Jobs, costs, owners → virtual starts/finishes|O(N) per map; checked time sums|Hand traces → dispatcher stage|
|Profiler `isolate`|Jobs + model → own clocks, witnesses|O(N), monotonicity|Removal test → small-set attribution|
|Planner `fit`|Earlier summaries → owner artifact|[Sparse budget](11_PLACEMENT_ALGORITHMS.md), disjoint dates|Tiny exhaustive check → local swaps|
|Pacer `release`|Initialized RAM window → due indices|1×, no catch-up rescheduling|Forced producer delay → packet batches|
|Ring `try_push/pop`|Immutable indices → ordered indices|Bounded O(1), never overwrite|Wraparound → vetted SPSC library|
|Worker `consume`|Queue → local books and stamps|No shared writer or timed file I/O|Serial digest → reserved storage|
|Instrumentation `record`|Clock reads → local numeric arrays|Bounded; flag overflow or inversion|Probe on/off → sampled counters|
|Configuration `validate`|Versioned config → resolved run plan|Reject implicit units, conflicting modes|Bad key → preset families|
|Runner `execute`|Run plan + inputs → evidence directory|Fail closed on incomplete outputs|Interrupt/drain → batch submission|
|Statistics `pair`|Valid rows + version table → denominators, differences|No many-to-many join, no loss|Duplicate-ID rejection → bootstrap|
|Report `render`|Aggregates → figures + provenance|Offline; protect licensed data|Recreate table → static demo|

## Data flow and schema

```mermaid
flowchart TD
  Raw[Raw record] --> Id[Session + source ordinal]
  Id --> Job[Key, type, IDs, side, ticks, quantity, clocks]
  Job --> Label[Barrier ordinal, successor, episode]
  Job --> Obs[Run, ordinal, observation kind, timings]
  Label --> Paired[One-to-one eligible join]
  Obs --> Paired
  Paired --> Daily[Daily counts and receipts]
```

- A source ordinal is monotone within the verified feed; it is not ITCH tracking number. For packets retain session, first message sequence, packet index and offset. Normalize integer ns, unsigned prices in 1/10,000 dollars for Price(4), quantities, exact padded name in metadata, dense key in jobs, old/new order IDs as applicable. Preserve source flags and raw clock separately; never represent absent times as zero.
- Job whitelist for worker model: A/F/E/C/X/D/U. System S, directory R, trading action H, cross Q and other supported non-book messages remain ordered control or audit records in serial preprocessing; account their counts and exempt service explicitly. Scoring segments are offline metadata. If a future control must mutate live state, enqueue ordered barriers for affected owners. Do not simultaneously mutate books from the dispatcher.
- Model row: run, ordinal, worker, ready, virtual start, cost, finish, own finish. Machine row: run, ordinal, worker, intended, issue, publish bounds, start, finish, sample flag. Never fill missing hardware fields with simulated estimates. Use distinct table names and axis labels. Reference version table holds session, symbol, episode, barrier ID, next ID, schedule and validity. Configuration may choose a clock but cannot provide future labels to a worker.

**Walkthrough:** an A message for a new visible bid references today's directory. Decoder validates body length, converts the order ID and price, assigns ordinal 401. The reference top rises and remains changed through its group. The next distinct price barrier determines the deadline later. Hash routes job 401 to worker 0. In simulation the worker's previous finish and the symbol's previous finish produce two clocks. In real replay only one actual finish is observed. After drain, join each to 401's reference, verify state, then aggregate into its input day. A later cancellation still needs order 401 even if its version expired.
