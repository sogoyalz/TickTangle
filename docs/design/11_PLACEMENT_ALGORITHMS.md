# 11 · Static assignments without looking ahead

Partition K stable venue-symbol keys among W workers, one owner per key for the whole session. No migration, dropping, price information or knowledge of tomorrow's bursts. All strategies use the same feed, active jobs, book and worker budget. Anchor the seed at **1729**; additional seeds 1730–1748 are sensitivity checks, never choose a lucky winner. Persist the assignment, including fallbacks. Stable hash is the unsigned big-endian first eight bytes of SHA-256 of UTF-8 `decimal_seed:venue:symbol`, modulo W. Resolve ticker changes or ambiguity before a session, otherwise treat as unseen and use this hash. Do not use a daily locate number across days.

## Features and cost notation

N events; B buckets over training dates; Z nonempty symbol-buckets. One pass O(N) for counts Vᵢ and work Cᵢ = sum of declared per-type costs. Average totals across training days with zero for absent symbols, flag listing changes separately. Xᵢᵦ = work in bucket b, Pᵢ = max Xᵢᵦ. Bucket duration h from session open; start at 100 µs, compare 10 µs, 1 ms and half-bucket offsets on development only. Use sparse rows and bound RAM by streaming days. Store integer work; avoid overflow when summing squares. Include all applicable training intervals in a given comparison. All methods need O(K) for saved owners. Complexities below exclude feature extraction.

|Method|Rule / pseudocode|Goal and input|Time; extra space|Strength, failure, verification|
|---|---|---|---|---|
|Random|For sorted keys draw one uniform worker with a specified seeded PCG64 generator.|Unstructured control; keys only|O(K log K); O(K) sorting|Quantifies luck, may cluster heavy names. Repeat seeds; check replayed map hash.|
|Stable hash|For each key set owner to digest modulo W.|Stateless spread; no fit|O(K) for bounded names; O(1)|Unaffected by other names; skew. Test against published local input/output vectors.|
|Volume|Pack V using procedure below.|Minimize maximum assigned message count|O(K log K + KW); O(K+W)|Cheap, ignores type. Equal unit costs must match cost map.|
|CPU|Pack C.|Minimize maximum historical work|Same|Handles mix; misses timing. Verify totals reconcile and no future timing used.|
|Individual burst|Pack P with C as tie-break.|Minimize maximum sum of separate peaks|Same after O(Z) scan|Conservative; peaks may never overlap. Verify independent time shuffles preserve full-bucket maxima. Not OPRA's undisclosed rule.|
|Co-burst|Greedily minimize added excess objective below.|Aligned demand X, C, W, h|O(K log K + WZ); O(Z+K+W) sparse with expected constant-time lookups|Captures joint demand, overfits dates and bucket edges. Verify against brute-force objective on tiny cases.|

    pack(weight): order keys by descending weight, then descending C for peak only, then key
    for each key: choose minimum (assigned weight, assigned key count, worker id)
                  assign once; increment totals

This is a longest-processing-time heuristic for fixed machines, not a proof of optimal bin packing. With all weights equal it should spread counts within one job. For W=1 every method agrees. For W≥K, use unique owners as a separate oracle, not an automatic property of hash.

## Candidate and controls

Let Lw,b be sum of assigned work in bucket b. Minimize **J = Σw,b max(0,Lw,b−h)²**. Excess work is a proxy for queues; it ignores spillover, ordering and quote lifetimes. Bucket jobs charge their work to their arrival bucket. If J is zero everywhere, report no discriminating objective rather than inventing overload. Add a control minimizing ΣL² on the same buckets to separate smoothing from overload avoidance.

    start all worker loads at zero; order keys by decreasing C then name
    for each key i:
        for each worker: sum change in J only over nonzero buckets of i
        choose smallest (change, total work, name count, worker id)
        update that worker's sparse load and total
    compare with CPU map; use exact FIFO replay, not J, for evaluation

Test ties on two workers: three equal-peak symbols X=[8,0], Y=[8,0], Z=[0,8], h=10. XY causes 36 squared excess; XZ causes none. Shift Y by one bucket and the preferred pairing changes. Large positive Pearson correlation can reflect tiny harmless variations; a rare shared spike can dominate queueing despite weak global correlation. Squared total load expands to pairwise dot products plus constants; normalized covariance removes magnitude and mean, both relevant to capacity. Graph analogy: **separate** heavy co-peakers (balanced max-cut-like), not standard min-cut joining them. No dense K² matrix required.

For very large Z, preselect top 64 CPU-heavy names on training only; freeze the remainder by CPU packing, then place those 64 against that background on identical fixed training segments. Include a paired CPU-only top-64 control. Bound memory by discarding buckets containing none of the 64 after background aggregation. If even this fails, reduce training intervals identically and disclose. Never omit test traffic. Optional one-pass pair swaps, accepting strict training objective decreases, only before freeze and only if justified. Simulated annealing, online migration and multi-objective weight searches are outside scope. Use fairness as a predeclared evaluation guard, not a knob optimized on the test set.
