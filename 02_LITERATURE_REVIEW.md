# 02 · What is left to investigate?

**Correction to the earlier pitch:** the public sharded decoder M10 is not a demonstrated historical Nasdaq ITCH replay. It explicitly describes a synthetic protocol. Still, a multi-threaded decoder plus a chart of throughput would substantially repeat existing work.

This is a bounded review of public sources through 2026-12-13, not an exhaustive patent search or a claim about private firms. [Source keys, links, dates and evidence strength](REFERENCES.md). Search families: exchange symbol/line assignment and historical bursts; ITCH sharding, markets and head-of-line blocking; stock-channel externalities; workload consolidation/peak coincidence; keyed stream scheduling; causal profiling; freshness, age, synchronization and deadlines. Look for four things together: fixed ordered symbol streams, quote-version deadlines, isolation witnesses and held-out fixed-resource placement. A vendor's silence is unknown, not absence.

|Existing work|Year|Research question|Method|Dataset|Key contribution|Overlap with TickTangle|Remaining research opportunity|
|---|---|---|---|---|---|---|---|
|Maciejewski M1|2026|How do packets and transactions queue?|Measured trace + receiver models|CME bursts|Packetization and receiver trade-offs|FIFO and sharding discussion|§4.4 explicitly lacks the necessary cross-instrument burst split; test another market|
|OPRA M2|2026 FAQ|How to balance options lines?|Nightly mapping, historical bursts/rates|Options traffic, unpublished input|Operational design for 96 lines|Static daily placement|Roots may split across lines; worker FIFO and BBO deadlines differ; joint optimization unknown|
|Parikh & Hassibi M3|2021|Predict exchange loads?|Forecasts, correlation, grouping|200 Nasdaq-listed stocks, daily volumes 2016–21|Predictive assignment study|Historical features and baselines|Microbursts in message work, not daily shares|
|Gai et al. M4|2012 title page|Do shared channels matter?|Channel boundaries, ticker changes|Historical consolidated equity quotes|Tests co-movement around channels|Stocks need not be independent|Local controlled replay, not identification of an exchange externality|
|Verma et al. S1|2009|Can shared servers save energy?|Workload characterization and placement|Enterprise utilization traces|Peaks matter in consolidation|Complementary loads|Sub-ms, indivisible ordered states and value lifetime|
|Nasir et al. S2|2015|Reduce stream skew?|Partial key grouping|Real and synthetic streams|Split heavy keys|Keyed assignment|Preserve serial order without state reconciliation|
|M10 decoder|2026 repo|Can books be sharded correctly?|Modulo routing + reference comparison|512 synthetic instruments in documented example|Single-writer design|Very close implementation skeleton|Use real ITCH and judge freshness, not just throughput|
|CppTrader M10|Live repo|How fast are handlers?|Offline processing|Historical Nasdaq example|Published throughput anchors|Decoder and book|Arrival spacing and attribution|
|Pico M11|Live product|Where is trading latency?|Network and application analytics|Customer traffic, proprietary|Operational visibility|Investigation workflows|Public reproducible intervention, not a claim to replace product|
|Yates et al. S4; Tang et al. S5|2019–21|How stale is a receiver?|Age processes and scheduling|Analytical models and simulations|Time since generation or desynchronization|Freshness objectives|Per-version opportunity loss, conditioned on isolation|
|Liu & Layland S6|1973|Which deadlines are schedulable?|Periodic task analysis|Analytic|Deadline scheduling theory|Miss indicator|Deadline unknown until later feed event|
|Dean & Barroso S3|2013|Why care about the tail?|System observations, mitigation|Large-scale services|Tail amplification|Shared resources and variability|Ordered updates cannot be dropped like redundant reads|
|Schroeder et al. S7|2006|Does load-generation style matter?|Queueing and experiments|Service workloads|Open vs closed behavior|Independent arrivals|Historical packet schedule plus price labels|
|Coz S8|2015|Which code speeds a program up?|Virtual speedup interventions|Parallel programs|Experiments, not just hotspots|Counterfactual reasoning|Intervene on competing jobs rather than code lines|

## What is and isn't new

An expiration is a conventional deadline miss with a retrospective, endogenous deadline. With ordered deliveries and generation at the chosen input, a version has zero positive time as the newest completed version before its successor arrives iff it misses that deadline. Tracking the full version process can recover the statistic. **Average AoI alone cannot.** A quiet book can have high age while perfectly current. Two one-second versions missed versus one two-second version missed can give the same total time behind but different counts. Synchronization duration complements the count. A price returning to an earlier value is still a new version.

Load prediction, longest-job-first packing, co-peak avoidance, event simulation, leave-one-out ablation and FIFO replay are established ideas. Correlation of financial returns is not correlation of processing costs. A contribution survives only if the raw assignment, reference labels, time assumptions and matched before/after examples are auditable. The assignment algorithm does not need to win.

Isolation is a cheap upper bound on avoidable misses in the specified model. A controlled real remapping at fixed resources is stronger for a deployment claim. A randomized paired placement intervention is stronger than correlating a ticker's volume with another's delay. Shapley allocation answers a different fairness question; it does not validate costs. See [profiler](10_INTERFERENCE_PROFILER.md).

**Defensible gap:** How often do positive-lifetime Nasdaq displayed price versions miss their successor specifically because of co-resident FIFO work under declared arrival and cost models, and how much of that gap can a static rule trained on prior dates recover on later dates? I found overlapping components, not a verified public answer to this exact experiment. Before publication rerun searches, include negative comparisons and contact authors if methods are unclear. If a match appears, label the work a replication with a clock/attribution sensitivity extension.
