# 01 · Learn it in the order the problem needs it

You do not need to become a trader before investigating a queue. You do need to know which number changed, why, and when a consumer could first have known. Work the examples with pencil before reading the implementation plans. Depth: **R** recognize and explain, **T** trace by hand and test, **D** design and defend before coding that component. [Reading sources](REFERENCES.md): M5/M8, S4/S7, S10–13.

## Lesson 1 · Market as a changing list

|Concept|Meaning and example|Why / where|Depth|
|---|---|---|---|
|Stock, exchange|A stock is ownership traded in shares. An exchange is a venue matching instructions; one stock can trade on many venues.|Registry key must include venue. One venue is not the national market.|T|
|Buyer, seller|Buyer seeks shares, seller offers them; both can wait or demand immediate action.|Side is stored with a live order.|T|
|Limit order|Buy 50 at at most $100, or sell 20 at at least $100.02. A marketable limit can trade immediately.|Only the displayed resting portion the feed announces becomes a book entry.|D|
|Market order|Buy now against available sellers, accepting available prices subject to venue protections. Quantity may cross levels.|Observe reported executions, do not infer a specific hidden incoming order.|R|
|Bid, ask, BBO|Highest displayed buy and lowest displayed sell. At 100.00 and 100.02 this is the best bid and offer.|Price-pair changes trigger offline labels.|D|
|Spread|Best ask minus best bid, here $0.02. Zero is locked; negative is crossed.|Flag nonpositive spreads, do not invent valid prices.|T|
|Order book / limit order book|Current resting orders; the displayed limit book groups price-constrained orders by side and price.|Reference state after each mutation.|D|
|Depth|Quantity at each price, not just at the best. Two bids of 40 and 60 at $100 give depth 100 there.|Deleting the last top order reveals deeper prices.|D|
|Market-data feed|Ordered messages reporting changes, not a periodic screenshot. A missing add can break a later delete.|Decoder and sequence checks.|D|
|L1, L2, L3|Common shorthand: top prices/sizes, aggregate depth by price, individual order events. Vendors differ.|Compute an L1 outcome from order-level visible data, retaining sufficient L2 totals.|T|
|Add|New ID 71 bids 40 at $100.|Insert and increase the price level.|D|
|Cancel vs delete|Cancel 10 leaves 30; delete removes all remaining.|Use the right decrement, not a new quantity.|D|
|Execution|A trade removes 15 resting shares, possibly the entire remainder.|Look up original level; a print need not be another removal.|D|
|Replace|Old ID 71 becomes 73 at another price and size.|Apply as one replacement rather than two artificial quotes.|D|

```text
price      side   visible lots          total shares
100.03     sell   82:60                  60
100.02     sell   81:20                  20   ← best ask
                         spread 0.02
100.00     buy    71:40 + 72:60         100   ← best bid
 99.99     buy    70:90                  90
```

Execute 15 of 81. Ask size becomes 5 but **no primary price change**. Delete 81 and the ask rises to 100.03. Cancel 10 of 71, replace the remaining 30 with 73 at 99.98, delete 72. Bid falls to 99.99, not 99.98. If you can derive all three remaining levels, read [book invariants](08_ORDER_BOOK_DESIGN.md).

## Lesson 2 · When information ages

|Concept|Meaning and example|Why / where|Depth|
|---|---|---|---|
|Event timestamp|A label in the producer's clock, e.g. ns since midnight. One µs = 1,000 ns.|Keep original precision and order. Resolution is not accuracy.|D|
|Packet arrival|Receiver observes a datagram carrying several messages. Two different exchange times can share a receive time.|Clock audit; do not subtract unsynchronized clocks.|D|
|Burst|Work is concentrated: 100 jobs in 5 µs despite a low one-minute average.|Sparse peak features and queue buildup.|T|
|High-frequency trading|Automated decisions over very short time scales. A strategy may depend on a timely price.|Motivation only. No trading, simulated fills or profitability claims.|R|
|Freshness|Whether the version is still the newest when made available. A price at 1 superseded at 6 has 5 units of life.|Version scoring; a fast job may still deliver stale information.|D|

**Quiz:** two versions generated at times 1 and 3 arrive in one packet at 7. Could an application receiving that packet have used the first between 1 and 3? No. This is why we distinguish clocks and collapse within-group changes. You can ignore options pricing, forecasting, portfolio theory, exchange fee models, matching priority and market-making strategies.

## Lesson 3 · A queue on paper

|Concept|Meaning and example|Why / where|Depth|
|---|---|---|---|
|Producer/consumer|One component releases jobs; another performs them. A dispatcher feeds two book workers.|Defines the timing boundary.|D|
|Service time|Time a worker spends on one job, e.g. 1 µs, excluding waiting in the queue.|Declared simulator input versus timed native interval.|D|
|Queueing delay|Time from admission until processing starts. A job arriving at 1 that starts at 8 waits 7.|Profiler separates delay from work.|D|
|Head-of-line blocking|A later quick job must wait behind a long earlier one.|FIFO is the proposed mechanism, not a universal feature of trading.|D|
|Throughput|Completed jobs per second. At 1 µs each a constantly busy ideal worker serves one million/s.|Capacity is not the time any one job waited.|T|
|Tail latency|Delay of unusually late jobs; p99 means at least 99% are at or below that sample value.|Check high quantiles and sample counts separately from means.|T|
|Backpressure|A full queue forces slowing, losing, or rejecting more work.|Historical market arrivals cannot be delayed to hide overload.|D|
|Open vs closed loop|A train timetable releases regardless of completion; a customer waits for a reply before asking again.|Open replay preserves independent arrivals.|D|
|Coordinated omission|A stalled client sends no requests during the stall, so its histogram misses waits those jobs would have experienced.|Measure from original intended release.|D|
|Discrete-event simulation|Advance logical clocks at event boundaries: finish = later of arrival and prior finish, plus cost.|Exact conditional prediction without sleeping.|D|
|Workload interference|Other symbols consume the same service capacity or disturb caches.|Model addresses queue work first, native path also includes machine effects.|D|
|Counterfactual|Repeat the same ordered stream without a rival while holding all else fixed under the model.|Separates an avoidable queue miss from a slow target.|D|

```text
toy time       0 1 2 3 4 5 6 7 8 9
shared worker  [------ B ------)[A)
alone            [A)       ^ successor at 6
```

The shared finish is 9, the own-only finish 2. Now move the successor to 2: both miss. Move it to 10: neither misses even though the extra delay is unchanged. That distinction motivates [the primary outcome](03_RESEARCH_FORMULATION.md).

## Lesson 4 · The machine underneath

|Concept|Meaning and example|Why / where|Depth|
|---|---|---|---|
|Process / thread|A process owns an address space; threads within it share memory but have separate execution state.|One native replay process, multiple workers. Shared memory needs rules.|T|
|Core|Hardware that executes instructions. A worker thread is software, not a reserved physical core.|Record physical mapping rather than equating thread and CPU counts.|T|
|Performance / efficiency cores|Different compute and power characteristics can give the same job different times.|M5 pilot variability, not proof of workload imbalance.|R|
|Scheduling|OS chooses runnable threads, e.g. a background task runs first.|Native finish may include preemption.|T|
|Context switch|CPU stops one thread and resumes another, disturbing timing and sometimes locality.|Investigate tail events, not a reason to erase them.|T|
|CPU affinity|Constrains or hints where a thread may run. Linux mask {2} is not proof that core 2 is exclusive.|Native control and run receipts.|T|
|Cache|Small nearby memory keeps recently used data, e.g. a frequently updated best price.|Changing co-residents can change actual service time.|T|
|Cache line|Unit transferred/cohered together. Nearby fields may share one; do not assume its size.|Counter placement and log layout.|T|
|False sharing|Two cores update different counters in the same line, forcing ownership traffic.|Separate producer and consumer counters, verify with controlled experiment.|D|
|Allocation|Requesting memory for each new price may touch allocator metadata or trigger growth.|Measure reserves and rehashes; use RAII so resource release follows lifetime.|T|

## Lesson 5 · Concurrency only after the model works

|Concept|Meaning and example|Why / where|Depth|
|---|---|---|---|
|Mutex|Mutual exclusion: one thread at a time may change protected state.|Good reference solution. Keep mutable books private instead of locking every update.|T|
|Atomic operation|Indivisible access to one object, e.g. publishing a ring cursor.|Does not atomically protect the entire book.|D|
|Memory ordering|Rules for visibility. Write job first, release-store position; consumer acquires that publication before reading.|Without synchronization a data race can make the whole program invalid.|D|
|Lock-free|At least one operation makes progress system-wide under the specified model; not necessarily every thread or every call.|Do not infer progress from using atomics. No need to invent a queue.|T|
|Ring buffer|Fixed slots reused cyclically. Capacity 4 means index 5 uses slot 1 after reclamation.|Bounded SPSC transport with explicit full/empty behavior.|D|

**Exit test:** draw which thread writes each field, explain both directions of publication, then explain what happens when a logger fills. Until you can, use only the deterministic engine. See [concurrency](09_REPLAY_AND_CONCURRENCY.md).
