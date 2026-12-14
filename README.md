# TickTangle

**Collateral Latency: Measuring and Mitigating Cross-Instrument Interference in Low-Latency Market Data Systems**

Research and engineering blueprint · December 2026 → August 2027. **Design only.** This directory contains no implementation, dataset, empirical findings or initialized project repository. Examples are synthetic unless explicitly identified as externally reported. A decision threshold is a proposal, not a measured rate.

**If you have five minutes:** [verdict](00_EXECUTIVE_SUMMARY.md) → [four-week pilot](05_PHASE_ZERO.md) → [first task](TASKS.md). If you are new to markets, begin with the [pencil exercise](01_LEARNING_GUIDE.md). The [master plan](PROJECT_PLAN.md) controls scope, dates, dependencies and architectural choices.

|Read when you need…|Document|
|---|---|
|A go/no-go decision, review disagreements and the interview question|[00 · Executive summary](00_EXECUTIVE_SUMMARY.md)|
|Markets, queues, CPU concepts and prerequisite depth|[01 · Learning guide](01_LEARNING_GUIDE.md)|
|Competition, novelty limits and source quality|[02 · Literature review](02_LITERATURE_REVIEW.md)|
|The exact definition of a missed price version|[03 · Research formulation](03_RESEARCH_FORMULATION.md)|
|Sample links, checks, clocks, rights and disk planning|[04 · Dataset guide](04_DATASET_GUIDE.md)|
|What might disprove the premise cheaply|[05 · Phase Zero](05_PHASE_ZERO.md)|
|Components, boundaries, schemas and diagrams|[06 · System architecture](06_SYSTEM_ARCHITECTURE.md)|
|Which tools to learn and which to defer|[07 · Technology stack](07_TECHNOLOGY_STACK.md)|
|Raw ITCH, visible orders and invariants|[08 · Order book](08_ORDER_BOOK_DESIGN.md)|
|Arrival pacing, memory visibility and measurement gates|[09 · Replay and concurrency](09_REPLAY_AND_CONCURRENCY.md)|
|Counterfactual receipts and double-counting traps|[10 · Interference profiler](10_INTERFERENCE_PROFILER.md)|
|Six static assignment policies and costs|[11 · Placement](11_PLACEMENT_ALGORITHMS.md)|
|What gets frozen, evaluated and reported|[12 · Experiment matrix](12_EXPERIMENTAL_DESIGN.md)|
|MacBook limits and the TTU route|[13 · Hardware guide](13_HARDWARE_GUIDE.md)|
|Proposed folders, standards and CI|[14 · Repository structure](14_REPOSITORY_STRUCTURE.md)|
|Hand-checkable expectations and test gates|[15 · Testing strategy](15_TESTING_STRATEGY.md)|
|Risks, fallback routes and features to cut|[16 · Risk register](16_RISK_REGISTER.md)|
|Report, demo and honest interview templates|[17 · Presentation plan](17_RESEARCH_REPORT_PLAN.md)|
|Milestones, decisions and time budget|[Project plan](PROJECT_PLAN.md)|
|64 individually scoped work items|[Task checklist](TASKS.md)|
|Primary sources, dates and evidence limitations|[References](REFERENCES.md)|

**Reading rule:** modeled arrival ≠ captured arrival ≠ your machine's observed finish. A modeled miss is not a lost trade. Use [the scope hierarchy](16_RISK_REGISTER.md) whenever a new feature competes with reproducibility.
