# 00 · TickTangle — the decision in two minutes

**Verdict: yes to a bounded pilot; no to committing eight months to a new placement algorithm yet.** A simple portfolio version is feasible. Existence of a meaningful effect at realistic costs, repeatability on an uncontrolled laptop and any improvement on future days are open questions. No benchmark has run.

> Hold Apple's messages and book logic fixed. Change only which other stocks share its worker. How often does that decide whether a price is still current by the time it is ready?

Imagine a service required to maintain many books for different strategies. A burst for B occupies a worker until time 8. A's new price arrives at 1, needs one unit of work and is replaced at 6. It finishes at 9 on the shared worker and 2 alone. **One modeled isolation-recoverable expiration.** If A itself occupies the worker until 8, the price still expires but another placement cannot rescue it. The numbers are invented. “Late” here is relative to the next visible input version, not a claim about missed trades.

## What is worth defending

The [review](02_LITERATURE_REVIEW.md) found shared-channel effects, peak-aware placement, stream partitioning, receiver queue modeling and working sharded book examples. None of those components is the originality claim. The strongest deliverable is an auditable explanation of **which versions expired because of shared FIFO work under a stated model**, with paired evidence of what a fixed worker budget actually recovered on later dates. That is a useful result even if ordinary count balancing wins. Public research did not establish exclusivity.

The greatest technical risk is the combination of the **arrival clock and the cost model**: exchange timestamps are not necessarily receiver arrivals, and an arbitrary service constant can manufacture or eliminate congestion. A packet archive was reachable at metadata level; the complete day and clock quality are unverified. Treat packet analysis as optional. No clean data means no empirical result. No calibration means a conditional parameter study only.

## Three separate review passes

These are analytical perspectives from this review, not endorsements by three independent people.

|Perspective|Objection|Design correction|
|---|---|---|
|Academic researcher|Deadline misses are established; event dependence and short lifetimes bias naive totals. Three dates do not establish generality.|One labeled observer, paired version IDs, common clocks, event and time weighting, date-level reporting, shifted placebo and explicit non-novelty.|
|Senior systems engineer|Isolation changes caches; a slow dispatcher can create its own misses. Last state alone is a weak test.|Two virtual clocks with identical services, native pairs in separate tables, probe/lag gates, transition as well as final equality.|
|Solo undergraduate|Learning ITCH, C++, real replay and optimization at once is an unrealistic first month.|CSV mechanics, then a no-book upper bound; delay the difficult parser decision. Keep native and packet tracks optional.|

**Disagreement resolved:** the researcher wants broad coverage; the engineer wants real arrival timestamps; the student needs a small first success. Begin with ten predeclared targets and all rival jobs, label the exchange clock as a model, and expand scope only after correct reconstruction and cost calibration. If narrowing, state precisely what population remains. The real fixed-resource placement comparison, not infinite isolation, determines actual recoverability.

## Finish line and first steps

**MVP:** an independently checked displayed-book reconstruction for chosen targets, preserved background traffic, deterministic shared and own clocks, hash versus a simple baseline, event witnesses, a held-out descriptive comparison and a synthetic demonstration. Estimate **230 hours** reduced, **292** research without native replay, **360** full planned route; extra learning can consume the buffer. Aim for 8–10 hours/week in term and 12–15 in summer. See [master plan](../../PROJECT_PLAN.md) for dates and contingencies.

**First five actions when development is authorized** ([task definitions](TASKS.md)):

1. P0-T01: work the bid/ask example and F1–F8 without code.
2. P0-T02: confirm terms, free space and campus support before moving data.
3. P0-T03: freeze pilot choices; validate a single AAPL sample and its paired CSV rows.
4. P0-T04: merge five small streams and derive price-version lifetimes; repeat with reverse tie order.
5. P0-T05: verify shared and isolated calculations on fixtures, then on the small sample. No prevalence claim.

**Beyond Phase Zero:** the [full gate](../../05_PHASE_ZERO.md) requires intact input, correct fixtures, ≥100,000 eligible target versions, ≥100 isolation-recoverable misses, ≥1 per 10,000, spread over both dates and multiple minutes, at adjacent plausible costs. If only an upper bound is available, authorize at most missing reconstruction/calibration work, not an optimizer. Recheck after measuring costs. Stop or narrow if it fails. Only a persistent residual after strong baselines justifies a new placement method.
