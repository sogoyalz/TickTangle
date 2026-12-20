# 03 · What counts as too late?

Read [the vocabulary](01_LEARNING_GUIDE.md) first. This is a **shared service** with clients for multiple stocks. If no client needs a stock and it can be filtered cheaply, filtering is the right baseline. The study does not force a single-stock trader to process every book. Unrelated means a different instrument, not proven economic independence.

## Freeze the unit of analysis

An instrument is a venue-specific security in a session. An event is a single decoded message, in immutable feed order. A worker owns a fixed set of books and serves one job at a time in first-in, first-out (FIFO) order. Data events modify orders; a quote is the ordered pair of **best displayed bid and ask prices on Nasdaq**. Depth-only events cost work but are not primary quotes. Repeat with price and displayed size as a separately labeled sensitivity. Not NBBO, an execution opportunity, or trading P&L.

The independent serial book applies *every* supported state delta. For each instrument and distinct input time, take the last state-changing book job at that time as the publication barrier, compare the group's final pair with its prior pair and score a new version only if changed. Count a return after an intervening different-time version as new. A→B→A inside one timestamp produces no new version. A trailing depth mutation in a group delays its barrier: report alternate first attainment of the final stable price within the group. This is a specified visibility convention, not a claim that every feed is atomic. Do not make an online worker wait for a future event: stamp every completion and join barriers offline. Record raw transitions, collapsed transitions and zero-duration exclusions.

Use only adjacent valid two-sided states in continuous regular trading, both prices positive and bid strictly below ask. Opening initialization establishes a baseline. On halt, auction boundary, missing side, locked/crossed state, nontrading transition or end of session, end the episode; censor its last version, never bridge it. Continue lawful book maintenance. Gap, malformed update or unknown state-changing type invalidates the affected scope until trusted reinitialization; if scope unknown invalidate the run. Record exclusions by reason. Do not silently delete a troublesome instrument.

Clock E: historical exchange time is a *modeled* arrival. Clock R: capture receipt at that observation point. Preserve sequence, never sort a feed by time. Report inversion count, size and clamped fraction; for an explicitly modeled ordered-delivery schedule use prefix maximum of observed timestamps. Investigate any reversal, block interpretation if ordering or clock integrity is unresolved. Group by effective time, retaining packet IDs. For multi-packet ties retain wire order, collapse by symbol and report sensitivity to dropping ambiguous groups. For the clock comparison also impose identical packet-end barriers in both runs and join on common version and successor IDs; report how many are unmatched. Never subtract E from R to infer one-way delay without clock calibration.

## Service model and endpoints

For ordered job i, arrival aᵢ, nonnegative service cᵢ, worker w, previous same-worker finish Fw, initially idle:

    sᵢ = max(aᵢ, Fw)       fᵢ = sᵢ + cᵢ       Fw ← fᵢ
    Wᵢ = sᵢ − aᵢ          Lᵢ = fᵢ − aᵢ = Wᵢ + cᵢ

For version q use its barrier job i, next distinct price-version arrival n in the same episode, lifetime D = n − aᵢ > 0. Availability is [fᵢ,n); equality gives zero useful time. Expiration E = 1[fᵢ ≥ n]. Keep a sensitivity band around equality based on measured timer uncertainty. No successor means censored, not a success. Account for every expired delta anyway: a later cancel can refer to its order. A stale published version does not prove an application acted on it.

Compute f⁰ with all and only that instrument's jobs at the **same** times and costs. I = 1[f⁰ ≥ n] is intrinsic to this model, including own backlog and service. P = 1[fᵢ ≥ n and f⁰ < n] is an isolation-recoverable miss. By induction removing jobs cannot increase completion for retained jobs, so E = I + P. Cross-instrument delay Δ = fᵢ − f⁰ ≥ 0 includes inherited delay. This decomposition is not generally true for independent machine runs. In a dispatch-aware variant replace ready time in both recurrences by the same exogenous admission time; keep original deadlines. Then I includes upstream delay; label it accordingly.

## Estimands

The primary outcome is **10,000 × ΣP / N** per day per placement, N all eligible versions, not just misses. Primary comparison is baseline minus proposed, paired on version IDs then equally weighted across held-out dates. Positive is better. Report numerator and denominator even when zero. An empty denominator is unavailable.

|Measure|Definition and interpretation|
|---|---|
|Total and intrinsic|ΣE/N and ΣI/N. Recovery share ΣP/ΣE only if misses exist.|
|Lifetime consumed|L/D, uncapped for severity; lost duration min(L,D). Additional lost duration min(L,D) − min(f⁰−a,D), summed over versions and divided by ΣD.|
|Timing|Empirical nearest-rank quantile sorted value at ceil(pN) for L, W, c and Δ. Report jobs separately from scored barriers.|
|Work|Per worker offered work Σc/T over arrivals in window T; may exceed 1. Utilization is occupied interval intersection with window divided by T, ≤1. Throughput completed jobs/T; separately counts arriving, enqueued, pending, dropped, drained.|
|Queue|Time-weighted waiting count excluding in-service job, peak, and depth seen at arrivals. Do not compare arrival samples with time averages.|
|Fairness|Per-symbol rates, equal-symbol mean, 95th percentile and maximum deterioration in misses per 10k with counts. Stratify D by **training** quantiles to separate naturally short lifetimes from placement harm.|

## Testable statements

H1: there is nontrivial modeled P under a credible native cost. Null: below the predeclared project relevance floor. H2: co-burst placement reduces P beyond the best locked simple baseline on future dates. Null: paired improvement ≤0; practical margin and harm guard in [experiments](../../12_EXPERIMENTAL_DESIGN.md). H3: the improvement depends on cross-symbol alignment. Null: breaking alignment leaves comparable improvement. H4: candidate ranking is stable to clock choice on matched records. Reversal challenges robustness. None is a claim about the market generating different traffic in response to our actions.
