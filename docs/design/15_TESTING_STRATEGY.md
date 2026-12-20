# 15 · Proof obligations before performance

Tests specified here are **planned, not executed**. All fixture times are invented integer µs; convert to ns exactly. `A(1,1;6)` means target barrier released at 1, cost 1, next valid version arrives at 6. A preceding lower-case `a` is an A job not itself the target barrier. Jobs listed in feed order, same worker unless noted. A deadline is defined at the input, not queued behind the test job.

|ID|Scenario|Exact expected outcome|
|---|---|---|
|F1|A(1,1;6)|Shared = alone = 2; W=0; P=I=0.|
|F2|B(0,8), A(1,1;6)|Start 8, W=7, finish 9 vs 2; P=1. Move B to another worker: finish 2.|
|F3|B(0,3), C(0,3), A(1,1;5)|7 vs 2, P=1. Remove either →4; two pivotal rivals, one miss.|
|F4|a(0,8), A(1,1;6)|9 vs 9; I=1, P=0. Even zero competitors cannot help.|
|F5|B(0,4), A(0,1;5)|Wire order B then A: 5 vs 1; equality expires. Reverse only as a different invented trace →1.|
|F6|B(0,3), A(4,1;6)|No overlap: both 5.|
|F7|B(0,4), a(1,2), A(3,1;6)|A finishes 7 vs 4. At target arrival backlog includes queued own work, Δ=3.|
|F8|A(1,5;6) after B(0,2)|7 vs 6, I=1 even with additional interference.|
|F9|Initial bid 100, then 101→102 in same packet/time, costs 1 each, arrival 2; successor at 5|One new barrier at finish 4, lifetime 3. Returning to 100 instead produces no new version in that group.|
|F10|Capacity two waiting slots, consumer paused, three attempts|Third rejected; no overwrite, exactly two drain, trial invalid.|
|F11|Price at 2, halt 4, resume 9, next price 10|First version censored; no lifetime 8. Re-establish baseline.|
|F12|Length 36 with 35 body bytes or missing transport sequence|Fail with offset/sequence; no scored suffix until reinitialized.|
|F13|Final price before end; invalid ask; crossed then valid|No invented end deadline, no cross-episode pair. Counters increment by reason.|
|F14|Raw ordered times 4,3,6|No sort. One inversion; diagnostic prefix maximum 4,4,6. Flag ties.|
|F15|B,C as F3 with deadline 4|Removing only one leaves equality miss; removing both rescues.|
|F16|Same symbol sizes change but prices constant|Zero price barriers; size-sensitive label changes. All mutations applied.|

## Test layers and gates

1. **Bytes:** create a known S header with length 12, one R, and a two-byte-boundary timestamp with nonsymmetric bytes. Exercise every truncation point, zero length, length/type mismatch, unknown code, invalid side, padded symbols, overflow and daily remapping. Test split reads at every byte. Packet extension adds heartbeats, session reset, duplicates, count mismatch, missing fragments and sequence holes. Reject or explicitly resolve before scoring.
2. **State:** hand-example in [book design](08_ORDER_BOOK_DESIGN.md); for each type include zero, invalid reference, partial and full reductions as applicable, same-level replace, different execution price and nonprintable C. Verify no mutation on rejected input. Generate at least 100 seeded valid histories with an independently maintained live ID set, then one invalid edit per history. Compare Python scan and C++ levels, BBO and every live ID after each small-trace event. Save minimized failing synthetic seeds, never proprietary input.
3. **Timing:** two independent methods, recurrence and explicit waiting-list simulation, must agree on generated small streams. Uniform time translation must leave delays invariant. Multiplying all times and costs by a positive integer must preserve classifications absent overflow. Removing work cannot extend a retained job's finish. Check equality E=I+P, no future leakage, full-day versus initialized chunk, one job assigned once and zero isolated-map P.
4. **Placement:** check stable seed vectors, deterministic tie breaks, degenerate all-equal and single-heavy workloads, unseen names, conservation and one-owner constraint. Enumerate every map for ≤6 symbols and ≤3 workers; compare objective arithmetic and report heuristic gap, do not require optimality. Force test outcomes to change in a dummy corpus and require training artifact unchanged.
5. **Concurrency:** exercise many ring wraps at tiny capacities, slow producer, stalled worker, early stop, drain, CPU migration, start synchronization and log overflow. Verify each ordinal exactly once, and per-symbol order. Run TSan separately from ASan/UBSan, fuzz decoder under time and memory limits. Repeat randomized valid interleavings and compare complete per-symbol mutation sequences. Race-tool silence is evidence, not proof.
6. **Analysis:** verify paired joins reject missing, mismatched or duplicate IDs. Test empty set, zero baseline, all censored, changed units, ties at quantile ranks, tiny tail samples, bootstrap determinism and held-out date guard. Repeat deterministic results from a clean environment; compare canonical hashes. Fail closed on discrepancies.

**Why remapping preserves state:** a per-symbol initial state is equal. Suppose it is equal after k jobs; the same next ordered job applied by the same deterministic transition gives the same state at k+1. Other symbols have disjoint state, so their interleaving cannot change this induction. The proof fails with shared mutable flags, loss, out-of-order updates or unsynchronized reset. Supply cross-symbol controls as immutable preprocessed metadata or proper barriers. Assert the premise with transition hashes and final state checks, not only totals.

**Performance suite, separate:** release builds on a documented host only. Run component blocks and [paired X12–13](../../12_EXPERIMENTAL_DESIGN.md). Track throughput, latency, allocations, resident size, producer lag and failure counters. A repeatable >10% deterioration in paired median under unchanged conditions triggers investigation, not automatic deletion or failure of correctness. Record noisy or unsupported results as such.
