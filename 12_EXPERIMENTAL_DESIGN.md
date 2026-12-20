# 12 · Evaluation contract to freeze before testing

This is a proposed protocol, not a completed preregistration. Timestamp and hash the final version with the code, the [cost model](05_PHASE_ZERO.md), exclusions, map and endpoint before opening held-out outcomes. [Definitions](docs/design/03_RESEARCH_FORMULATION.md) · [data roles](04_DATASET_GUIDE.md).

The [frozen Phase 7 protocol](docs/analysis_protocol_v1.md) is the governing
analysis for the reduced model-only route.

## Scope and pairing

Default: entire decoded Nasdaq session from initialization, all supported displayed-book instruments as workload; continuous 09:30–16:00 ET regular-book price versions as outcomes after filters. Keep jobs outside scored intervals for state and carry. Label early 09:30–10:00, middle 10:00–15:30, late 15:30–16:00; exclude auction crosses themselves. Reduced plan: predeclare the exact pilot windows and targets, retain all competing service jobs, restrict inference to them. No retrospective universe selection. If target list changes, version the protocol before opening test data.

Fit on Dec 8–10 2025, choose one h and one nonrandom simple comparator among count, CPU and peak by lowest mean daily P on Dec 11–12, ties CPU then count then peak; choose h by candidate P, ties 100 µs then smaller h. Freeze costs, choices and thresholds. Refit maps on Dec 8–12; evaluate Dec 16, 17, 18 once. Show every baseline. An accidental peek makes that date development; disclose it and acquire a new later date or label the analysis exploratory. Do not call three nearby dates independent replications of a market regime.

Controls C: same ordered job and eligible version IDs, session, clock, service vector and admission convention, no losses, same number of workers (primary 2), buffer policy, warm-up, replay at 1×. For hardware also same processor set, machine, power policy, compiler/flags, queue capacity, stamps, immutable book logic, inputs in RAM and logging. Change only the indicated factor; compare each row to its own matched control. Deterministic simulator has no physical queue capacity or compiler-dependent service. A zero factor means no variation to test.

## Experiment matrix

E = exchange model; R = receiver packet clock; D = development; T = locked dates; F = authored fixtures. P denotes isolation misses per 10k unless specified. Run X0–X4 first; others are budgeted checks, not an exhaustive Cartesian product.

|ID|Research question|Hypothesis|Dataset|Vary|Hold|Metrics|Success criterion|Failure interpretation|
|---|---|---|---|---|---|---|---|---|
|X0|Is attribution correct?|Known clocks reproduced|F|Rival jobs|C except fixture change|f, f⁰, I, P|All exact|Block inference|
|X1|Is there headroom?|H1|Dec 8–9 E|Own vs shared|C|P, episode count|[Pilot gates](05_PHASE_ZERO.md)|Insufficient or negligible|
|X2|Do simple rules suffice?|Volume/CPU absorb most P|D E|Six maps|C|P, J, tail|Residual gate in pilot|Skip optimizer if little left|
|X3|Does placement recover useful time?|H2|T E|Candidate vs locked baseline|C|Daily paired P, lost time, harm|Practical guard below|No credible advantage|
|X4|Is timing important?|H3|D E|Aligned vs independently shifted training buckets|C, same test workload|Gain distribution|Observed gain above 95th shifted percentile|Timing mechanism weak|
|X5|Are costs driving result?|Direction robust|D then locked sensitivity T|Constant vs mixed vs ±25% costs|C except cost, frozen maps|P, I, rank|Sign stable, absolute values shown|Model-dependent|
|X6|Does more capacity help?|Diminishing P|D E|1, 2, 4 workers; oracle|C except W and remap|P, utilization, queue|Zero P for oracle; no claim of monotonic hash|Imbalance or self-bursts|
|X7|Is universe important?|Other jobs matter|D E|Targets, training top 100 plus targets, all|Fixed target outcomes, maps, C|P on same targets|Nondecreasing on nested fixed maps|Model/inclusion bug if violated|
|X8|When is it concentrated?|Effect varies by session|D E|Early/mid/late and Dec 10 13:55–14:05 vs matched Dec 8–9|C except interval|P, work, realized price-change rate|Report strata, not causal test|Event not special|
|X9|Do tails depend on skew?|Hot key dominates|F|Uniform, heavy key, aligned, disjoint|Equal total, C|Queue, I, P|Analytic order on constructed cases|Proxy may fail|
|X10|Is it a clock artifact?|H4|Aug 22 2023 same PCAP|E vs R|C except schedule; frozen hash vs prefit early-window map|Common IDs, P, rank|Same sign beyond timestamp ambiguity|Clock-limited conclusion|
|X11|Does version choice matter?|Not just ties|D E|Price vs price+size, group barriers|Same jobs and maps|N, P, censoring|Sensitivity disclosed|Narrow endpoint|
|X12|Does measuring perturb?|Small probe effect|Initialized D windows|Off, sampled, full|Hardware C|Throughput, lag, state|≤5% median throughput change, same state|Reduce probes or withhold tails|
|X13|Does the model transfer?|Directional agreement|Initialized untouched windows|Placement within randomized pairs|Hardware C|Measured E, lag, service, dispersion|Valid pairs, same direction|Model-only finding|
|X14|Does h matter?|Not bucket edges|D E|10, 100, 1000 µs and half shifts|C|P and J|Stable ranking or declared dependence|Timing fragile|

X4: within each 5-minute training block circularly rotate each symbol's entire bucket vector by an independent random whole-bucket offset. Preserve totals and peak values within blocks; break coincidence, not intraday volume profiles. Repeat 99 times if practical, minimum 19 exploratory. Refit with h fixed; replay the unchanged validation days. This is a placebo, not a formal exchangeability proof. For X10 fit only on earlier windows of that same capture, then hold owners common under both clocks. Never train a 2023 predictive claim on 2025.

## Decision rules and uncertainty

- Example **design margins**, to accept or change before freeze: X3 needs mean reduction ≥1 miss/10k, strictly positive on ≥2 of 3 dates, no date worse by >1/10k, and no target with ≥10,000 eligible pooled versions harmed by >5/10k. Show smaller names separately; if no adequately covered names, fairness unresolved. Count rescued and newly harmed versions separately. A practical pass is descriptive, not statistical proof.
- For each date compute 10,000 × (rescued − newly harmed)/N. Also show pooled rate and relative reduction only if baseline nonzero. Publish per-date counts, worst symbols, raw paired differences and range. Never bootstrap individual messages independently. Three dates cannot support a persuasive population confidence interval; even all three signs agreeing has two-sided sign probability 0.25 under independent fair signs.
- Optional conditional 95% intervals: partition by session stratum, form paired contiguous 5-minute blocks of already-scored numerators and denominators, resample **same block indices** for both maps, recompute ratios and equal-date mean for 2,000 draws. Report 2.5/97.5 percentiles, repeat with 1 and 15 minutes. Never reset queues at block edges. Do not compute where too few blocks, unique shock, unstable dependence or zero denominator dominates. These describe within-trace uncertainty, not new trading dates. With many more dates resample whole paired dates or consecutive date blocks. See S9 in [references](docs/design/REFERENCES.md).
- Show median, p95, p99, p99.9, p99.99 with eligible sample count. Require ≥100 expected observations beyond any quoted tail (p99.99 needs ≥1 million), plus multiple episodes; otherwise suppress it or label exploratory. Dependence lowers effective sample size. If zero misses, give observed exposure and clustering, not proof of zero population risk.
- For X12–13 use two untimed warmups and aim for ten randomized AB/BA pairs per window on the same machine. Record failed trials and reasons; compare within-pair differences, median and range. If only a few pairs pass the timing checks, describe them without intervals. Repeating one day measures machine noise, not market diversity. Secondary cuts are exploratory, not opportunities to rescue a failed primary outcome.
