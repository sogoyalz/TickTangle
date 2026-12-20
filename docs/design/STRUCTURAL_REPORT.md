# TickTangle structural report

**Review date:** December 13, 2026 · **Snapshot:** design v0.1 · **Scope:** local `TickTangle/` project and its companion archive, not a verified GitHub revision

## Executive summary

**TickTangle is a research specification, not a runnable market-data system.** The supplied project contains 22 Markdown files. The adjacent ZIP contains the same 22 files, byte for byte. Neither directory examined is a Git checkout. No source code, executable tests, dependency manifests, workflows, datasets or measurements were available. The connected GitHub search did not identify a matching repository. This report therefore audits the delivered structure and technical contracts; it cannot certify an implementation or its development history.

The project asks whether work on one stock can delay another stock's price update until it is already obsolete. Its strongest design choice is to separate **correct book state**, **simulated timing under fixed assumptions**, and **observed timing on a particular machine**. The proposed experiment could explain individual failures without pretending they represent lost trades.

**The first change should be to the order of decisions, not to the placement algorithm.** The plan asks for a calibrated decision before the definitive clocks, deadline joins and attribution checks are scheduled. It also places boundary handling inside a price-change loop in the pilot sketch. A literal implementation could count a quote across a trading halt. Resolve these issues and define what the consumer can actually observe before interpreting a miss rate.

| Decision | Assessment |
|---|---|
| Can a developer build, run or reproduce results from this snapshot? | **No.** It contains a design, task list and expected examples, not an executable project. |
| Is the proposed core worth evaluating? | **Yes, conditionally.** Prioritize one correct, auditable comparison at fixed resources. Do not assume a useful effect or an optimizer win. |
| What was verified? | All 22 files, archive integrity and parity, 84 local link occurrences, 64 task IDs, 66 explicit prerequisite references, task-hour totals, and a limited credential-pattern screen. |
| Application test status | **Not run: no runnable tests.** Code coverage, throughput, latency and empirical miss rates are unavailable. |
| Maturity | **2.4/10 for delivered engineering evidence**, not a grade for the idea or an unseen codebase. See [method](#12-project-maturity-assessment). |
| Audit limitation | A source-level review requires the intended `owner/repository` and revision, or a checkout including Git metadata. No local file was inaccessible. |

## Table of contents

- [Scope, evidence and inspection limits](#scope-evidence-and-inspection-limits)
- [1. Project overview](#1-project-overview)
- [2. Repository structure](#2-repository-structure)
- [3. System architecture](#3-system-architecture)
- [4. Codebase analysis](#4-codebase-analysis)
- [5. Dependency analysis](#5-dependency-analysis)
- [6. Data flow and storage](#6-data-flow-and-storage)
- [7. Testing and reliability](#7-testing-and-reliability)
- [8. Performance and scalability](#8-performance-and-scalability)
- [9. Security analysis](#9-security-analysis)
- [10. Development infrastructure](#10-development-infrastructure)
- [11. Technical debt and findings](#11-technical-debt-and-findings)
- [12. Project maturity assessment](#12-project-maturity-assessment)
- [13. Improvement roadmap](#13-improvement-roadmap)
- [Appendix: reproducible inspection notes](#appendix-reproducible-inspection-notes)

## Scope, evidence and inspection limits

The working directory contained `TickTangle/` and `TickTangle-Blueprint.zip`. The project name, root README, master plan and the ZIP's common path prefix all point to `TickTangle/` as the project root. `14_REPOSITORY_STRUCTURE.md:3` also identifies the expected root documents. All `filename:line` references are **relative to that directory**, 1-based, and refer to the original files. Counts exclude this newly created report. A proposed filename is not evidence that it exists.

| Label | Meaning |
|---|---|
| **Verified** | Directly observed in the supplied files, the directory inventory, archive comparison or a read-only check. A verified statement that a document specifies something is not verification of the behavior. |
| **Proposed** | A future subsystem, rule, tool or experiment specified in the documents. |
| **Derived** | A consequence of stated rules, including hand-worked counterexamples. Not a benchmark, test run or market observation. |
| **Recommendation** | A suggested change or acceptance criterion. Nothing in the roadmap was implemented during this audit. |

**Inspection boundary.** Recursive enumeration included hidden entries and did not rely on Git ignore rules. The review covered all original Markdown documents, including pseudocode, tables, diagrams, references and task definitions. The archive was read without extracting it. No graph index was available; checks used the actual files. Git root, status, log and remote queries could not resolve a repository. Name searches of connected repositories and a code search yielded no verified TickTangle origin. That does **not** establish that no remote exists. An unrelated similarly named project was not substituted.

**Not inspectable:** application source, compiled artifacts, configuration files, dependency resolution, Git objects and prior revisions, branches, reviews, CI logs, secrets in history, deployment settings, market captures, generated outputs and actual hardware behavior. No external datasets were downloaded. The 90 HTTPS link occurrences were inventoried, not validated against live publishers, licenses or particular source revisions. No third-party project cited as prior work was treated as local code.

## 1. Project overview

**Verified stage.** [The master plan](../../PROJECT_PLAN.md) identifies a single-student design, version 0.1, targeting August 31, 2027 (`PROJECT_PLAN.md:3`). The decision log records design only (`PROJECT_PLAN.md:44`). The task list is explicitly pending (`TASKS.md:1`), and the test specification explicitly says the tests have not run (`15_TESTING_STRATEGY.md:3`). These statements agree with the physical inventory, not just `README.md:5`.

**Problem.** A shared service must maintain multiple instruments' displayed orders. Even when it applies every update correctly and in order, a price can finish processing after the next distinct price arrives. The question is how often competing work makes the difference, and how much a different assignment can actually recover with the same number of workers. A consumer interested in only one stock may instead filter traffic; that is a different workload (`03_RESEARCH_FORMULATION.md:3`).

**Scope.** The proposed quote is the best displayed bid and ask **prices** on one venue. It is not a consolidated national quote, an executable strategy, a fill model or a profit estimate. Depth changes still consume work. Live order handling, alpha prediction, multi-venue integration and a commercial service are excluded (`03_RESEARCH_FORMULATION.md:7`, `16_RISK_REGISTER.md:27`).

| Area | Delivered in this snapshot | Planned, not delivered |
|---|---|---|
| Research | Definitions, literature comparisons, source ledger, date split and hypotheses | Verified inputs, frozen protocol and measured outcomes |
| Ingestion | Message descriptions and validation rules | Streaming gzip reader, decoder, daily registry, error inventory |
| State | Displayed-order invariants and hand examples | C++ book, independent Python reference, checkpoints |
| Timing | FIFO equations and counterfactual pseudocode | Simulator, matched version records, independently checked receipts |
| Assignment | Six named policies, objective and controls | Fitted maps, locked comparison and harm assessment |
| Native experiment | Ring ownership, pacing and rejection criteria | Timed worker pipeline and measurement evidence |
| Delivery | Proposed layout, 64 tasks, test and reporting plans | Build, CI, project license file, runnable fixtures and reproduction bundle |

**Languages.** Markdown is the only on-disk document format inside the original project. Mermaid and text are embedded in Markdown. C++20 and Python 3 are the proposed implementation languages, not detected source languages (`07_TECHNOLOGY_STACK.md:7`, `07_TECHNOLOGY_STACK.md:8`).

## 2. Repository structure

### Complete tree before this report

```text
TickTangle/
├── 00_EXECUTIVE_SUMMARY.md
├── 01_LEARNING_GUIDE.md
├── 02_LITERATURE_REVIEW.md
├── 03_RESEARCH_FORMULATION.md
├── 04_DATASET_GUIDE.md
├── 05_PHASE_ZERO.md
├── 06_SYSTEM_ARCHITECTURE.md
├── 07_TECHNOLOGY_STACK.md
├── 08_ORDER_BOOK_DESIGN.md
├── 09_REPLAY_AND_CONCURRENCY.md
├── 10_INTERFERENCE_PROFILER.md
├── 11_PLACEMENT_ALGORITHMS.md
├── 12_EXPERIMENTAL_DESIGN.md
├── 13_HARDWARE_GUIDE.md
├── 14_REPOSITORY_STRUCTURE.md
├── 15_TESTING_STRATEGY.md
├── 16_RISK_REGISTER.md
├── 17_RESEARCH_REPORT_PLAN.md
├── PROJECT_PLAN.md
├── README.md
├── REFERENCES.md
└── TASKS.md
```

**Verified:** 22 regular files, 139,744 bytes, 983 newline-terminated lines, no subdirectories, symlinks or executable files. There were no dependency, cache or generated build directories to omit. `../TickTangle-Blueprint.zip` is a sibling distribution copy, not a source directory. The `src/`, `apps/`, `python/`, `tests/`, `configs/` and `.github/workflows/` paths in `14_REPOSITORY_STRUCTURE.md:6` are inside a fenced example.

### File guide for a new contributor

| File | Responsibility and useful starting point |
|---|---|
| [README.md](../../README.md) | Navigation entry point. Line 7 gives the reading order; its local links reach all 21 other originals. |
| [PROJECT_PLAN.md](../../PROJECT_PLAN.md) | Controlling scope. Decisions A1–A7 start at line 9, routes at 19 and change tracking at 40. |
| [TASKS.md](TASKS.md) | Pending work, dependencies, hours and definitions of done. Start at line 7; check route-specific conditions at 53 and 67. |
| [REFERENCES.md](REFERENCES.md) | 11 market and 14 systems source keys, starting at lines 9 and 25. Line 40 records access limitations. Not a package manifest. |
| [00_EXECUTIVE_SUMMARY.md](00_EXECUTIVE_SUMMARY.md) | Pilot rationale, competing perspectives and proposed minimum outcome at line 29. |
| [01_LEARNING_GUIDE.md](01_LEARNING_GUIDE.md) | Order-book exercise at line 24, clock distinctions at 35, queue and concurrency prerequisites at 47 and 87. |
| [02_LITERATURE_REVIEW.md](02_LITERATURE_REVIEW.md) | Prior-art comparisons and limitations. Line 32 frames a research gap, not a verified exclusivity claim. |
| [03_RESEARCH_FORMULATION.md](03_RESEARCH_FORMULATION.md) | Normative observer, eligibility, clocks, equations and denominators at lines 7, 11, 13, 19 and 28. |
| [04_DATASET_GUIDE.md](../../04_DATASET_GUIDE.md) | Candidate sources, historical dates, clock quality and private acquisition rules at lines 17, 25, 40 and 52. |
| [05_PHASE_ZERO.md](../../05_PHASE_ZERO.md) | Pilot selection, no-book count bound, calibration, pseudocode and decision rules at lines 11, 18, 26, 30 and 46. |
| [06_SYSTEM_ARCHITECTURE.md](06_SYSTEM_ARCHITECTURE.md) | Proposed components, three diagrams and logical record fields. Interface table begins at line 42. |
| [07_TECHNOLOGY_STACK.md](07_TECHNOLOGY_STACK.md) | Default vs optional tools at lines 7–16; exclusions at 18. |
| [08_ORDER_BOOK_DESIGN.md](08_ORDER_BOOK_DESIGN.md) | Framing, message transitions, order/level representation and state checks at lines 7, 11, 23 and 38. |
| [09_REPLAY_AND_CONCURRENCY.md](09_REPLAY_AND_CONCURRENCY.md) | Logical vs native execution; intended time, ring contract and measurement gates at lines 5, 12, 19 and 25. |
| [10_INTERFERENCE_PROFILER.md](10_INTERFERENCE_PROFILER.md) | Paired virtual clocks at line 7; invented receipt at 16; individual-removal pitfalls at 45. |
| [11_PLACEMENT_ALGORITHMS.md](11_PLACEMENT_ALGORITHMS.md) | Key normalization and seed, workload features, policies and sparse fallback at lines 3, 7, 11 and 37. |
| [12_EXPERIMENTAL_DESIGN.md](../../12_EXPERIMENTAL_DESIGN.md) | Date separation at line 9, X0–X14 at 19, placebo at 35, practical and uncertainty rules at 39. |
| [13_HARDWARE_GUIDE.md](13_HARDWARE_GUIDE.md) | Local, borrowed and campus options; unconfirmed access at 15; capacity worksheet at 33. |
| [14_REPOSITORY_STRUCTURE.md](14_REPOSITORY_STRUCTURE.md) | Future layout and boundaries at lines 6 and 24, publication hygiene at 30, CI at 32 and receipts at 34. |
| [15_TESTING_STRATEGY.md](15_TESTING_STRATEGY.md) | 16 proposed fixtures beginning at line 7; six test layers at 26; state equivalence argument at 33. |
| [16_RISK_REGISTER.md](16_RISK_REGISTER.md) | 19 planning risks beginning at line 7, minimum scope and ordered cuts at 27 and 29. Not an incident log. |
| [17_RESEARCH_REPORT_PLAN.md](17_RESEARCH_REPORT_PLAN.md) | Intended research report, synthetic demonstration at 27, interview and résumé templates at 35 and 48. No results. |

**Duplication and placement.** The 22 original file hashes are distinct. The ZIP duplicates the reviewed inputs but serves as a snapshot; it does not contain this report. There is no evidence that a file should be deleted. The principal maintenance risk is repeated policy: the summary, pilot, experiment protocol, task table and master plan each describe parts of the same gates. Prefer links to a single decision rule over separately edited copies. The presentation plan is not the same deliverable as this structural audit.

## 3. System architecture

### Actual structure

There is a document dependency graph, not a running process. The following diagram shows how to read the material. Arrows indicate navigation or specification dependencies, not imports or runtime calls.

```mermaid
flowchart TD
    Index[README] --> Plan[Master plan and decisions]
    Index --> Learn[Learning guide and prior work]
    Learn --> Sources[References]
    Plan --> Tasks[Pending tasks and gates]
    Plan --> Contract[Research formulation]
    Contract --> Pilot[Data guide and pilot]
    Contract --> Architecture[Architecture and component designs]
    Architecture --> Tests[Testing strategy]
    Pilot --> Protocol[Experiment protocol]
    Tests --> Protocol
    Protocol --> Report[Future research report]
    Plan --> Risks[Risk register and scope cuts]
```

### Proposed software architecture

The intended system is a local, file-driven pipeline with two timing paths and an independent reference path. The serial book establishes **what** happened. The simulator predicts **when** it would have completed. Native replay measures **when it did** on a specific setup. Only an offline analysis step combines them (`06_SYSTEM_ARCHITECTURE.md:3`, `06_SYSTEM_ARCHITECTURE.md:38`).

```mermaid
flowchart LR
    Config[Validated configuration] --> Run[Run controller]
    Input[Private archive or synthetic fixture] --> Decode[Framing and decoding]
    Decode --> Registry[Session registry and normalization]
    Registry --> Trace[Ordered immutable jobs]
    Registry --> Control[Session and trading controls]
    Trace --> Book[Serial displayed book]
    Control --> Book
    Book --> Labels[Offline versions and exclusions]
    Trace -->|Earlier dates only| Train[Feature extraction and placement]
    Train --> Owners[Frozen owner map]
    Owners --> Model[Shared and isolated FIFO clocks]
    Trace --> Model
    Run --> Model
    Trace --> Native[Optional paced worker replay]
    Owners --> Native
    Run --> Native
    Labels --> Pair[Offline version pairing]
    Model --> Pair
    Native -.-> Pair
    Pair --> Results[Separate model and machine reports]
```

**Patterns and trade-offs:**

- **Immutable input, separate consumers.** The same ordered record IDs support reference reconstruction, virtual clocks and optional hardware. This permits direct comparison without feeding future deadlines into scheduling. A shared decoder error can still contaminate every path.
- **One writer per instrument.** A static owner map avoids reconciling concurrently modified books. It cannot divide a single hot instrument across workers. An owner is not a guarantee of exclusive CPU access.
- **Independent reference.** A simple Python scan on small histories is intended to challenge the C++ data structures. A second consumer of the same normalized jobs cannot by itself prove that the raw decoder interpreted the bytes correctly.
- **Offline evidence.** Configuration, job identity, service assumptions and final output digests are the integration surface. `14_REPOSITORY_STRUCTURE.md:24` assigns I/O and error reporting to thin command-line interfaces. There is no deployed service or interprocess API.

## 4. Codebase analysis

**Verified:** there is no `main`, package entry point, script, class declaration, implementation unit or import graph. No concrete class design, dead code, unreachable branches, redundant executable logic or unfinished stubs can be assessed. The names below are conceptual interfaces from `06_SYSTEM_ARCHITECTURE.md:42`, not discovered symbols. The technical review concerns their contracts.

### Proposed execution flow and module dependencies

| Stage and interface names | Required input → result | Responsibility and boundary |
|---|---|---|
| 1. `validate`, `execute`, `catalog` | Configuration and source receipt → resolved run and inventory | Resolve units, assumptions and provenance before scoring; stop on incomplete inputs. Lines 42, 57–58. |
| 2. `next`, `resolve`, `emit`, `iterate` | Framed bytes and session state → ordered jobs plus control records | Resolve daily instrument identifiers. Count every record; emit bounded errors rather than partial silent success. Lines 43–45, 48. |
| 3. `apply`, `observe` | Same-symbol mutations and status → displayed state, versions and exclusions | Apply each mutation once. Determine eligibility and successors offline. No placement decisions. Lines 46–47. |
| 4. `fit`, `owner` | Prior-date summaries and stable keys → frozen assignment | Fit on permitted earlier records; resolve unseen keys deterministically. Lines 49, 52. |
| 5. `advance`, `isolate` | Identical jobs, admissions, service vector and owner map → two virtual finishes | Advance one worker and one instrument clock per job. Use version labels for reporting only. Lines 50–51. |
| 6. Optional `release`, `try_push/pop`, `consume`, `record` | Initialized in-memory jobs and intended times → observed timing rows | Pace independently of completion, preserve per-symbol order, drain and validate. Lines 53–56. |
| 7. `pair`, `render` | Eligible IDs and observations → daily estimates, harm counts and receipts | Reject duplicate or missing joins, separate measured and simulated results and filter public content. Lines 59–60. |

### What the numerical contract guarantees

For a job arriving at `a` with nonnegative service `c`, the proposed shared finish is `f = max(a, previous_worker_finish) + c`. The own-only finish `f0` uses the same recurrence with the previous finish for that instrument alone. For an eligible version whose successor arrives at `n`:

| Symbol | Definition | Interpretation |
|---|---|---|
| `E` | `f >= n` | Shared completion leaves no positive time before the successor. |
| `I` | `f0 >= n` | Isolation would not help under the chosen costs and arrivals. |
| `P` | `f >= n` and `f0 < n` | Isolation would prevent this particular expiration. |
| `N` | Number of eligible versions, not number of jobs | The daily rate is `10,000 × sum(P) / N`; no rate when `N = 0`. |

**Derived:** deleting competing jobs cannot delay retained jobs when their costs, order and admissions are fixed. Thus `f0 <= f` and `E = I + P`. If maps A and B use the same eligible versions, costs and admissions, `I` is identical, so `sum(P_A − P_B) = sum(E_A − E_B)`. The profiler explains **which** misses were intrinsic; it does not supply a second independent improvement metric. There is no such guarantee across real executions with changing cache state or scheduler delays (`03_RESEARCH_FORMULATION.md:19`, `03_RESEARCH_FORMULATION.md:24`, `10_INTERFERENCE_PROFILER.md:14`).

**Worked specification example, not a test result.** Fixture F2 has B occupying a worker from 0 to 8 µs. A arrives at 1, needs 1 µs and is superseded at 6. Finishes are 9 shared and 2 isolated, so `E=1`, `I=0`, `P=1`. Removing B proves an effect in the model; proving that a real two-worker assignment helps also requires checking what happens to the instruments moved elsewhere (`15_TESTING_STRATEGY.md:8`, `10_INTERFERENCE_PROFILER.md:16`).

**Modularity assessment.** The proposed decoder, book, scheduler and scorer have distinct responsibilities. The highest coupling lies in session control, time-group membership, checkpoint carry and identity across traces. These are more important to specify than a class hierarchy. A shared scheduler reading the next deadline would invalidate the experiment even if all final books matched. A reader should be able to run the timing path without access to the successor table.

## 5. Dependency analysis

**Verified:** no manifest, lockfile, vendored library, submodule configuration, package installer, build script or action definition exists. No resolved direct or transitive version is available for unused-package, age, license, compatibility or vulnerability checks. A package mentioned in prose is not an installed dependency.

| Proposed external dependency | Purpose and status | Evidence |
|---|---|---|
| Python 3 standard library | Pilot CSV/ZIP processing, independent small oracle, configuration and tests; not a proxy for native service latency. | `05_PHASE_ZERO.md:7`, `07_TECHNOLOGY_STACK.md:7` |
| C++20 standard library, Apple Clang, Linux Clang/GCC | Typed binary decoding, order storage, integer simulation and optional workers. Compiler versions and supported library features not pinned. | `07_TECHNOLOGY_STACK.md:8`, `08_ORDER_BOOK_DESIGN.md:23` |
| CMake, CTest, preferred Ninja | Planned native build and test driver. Make is an alternative backend. No usable preset exists. | `07_TECHNOLOGY_STACK.md:9`, `14_REPOSITORY_STRUCTURE.md:7` |
| zlib; optional Zstandard and offline packet reader | Historical gzip input; extra compression and capture support only on the separate receiver track. | `07_TECHNOLOGY_STACK.md:10`, `04_DATASET_GUIDE.md:40` |
| NumPy, Matplotlib | Arrays, quantiles, seeded draws and static analysis plots. NumPy's specified generator matters to the random placement control. | `07_TECHNOLOGY_STACK.md:12`, `11_PLACEMENT_ALGORITHMS.md:11` |
| PyArrow/Parquet, Polars or DuckDB, pandas, SciPy, Jupyter | Conditional analysis and storage options, not a cumulative installation list. Demonstrate a need before selecting a second data path. | `07_TECHNOLOGY_STACK.md:12` |
| GoogleTest, Python `unittest`, libFuzzer, ASan/UBSan and separate TSan | Planned correctness, malformed-input and race checks. Catch2 is an alternative, Hypothesis optional. | `07_TECHNOLOGY_STACK.md:13`, `07_TECHNOLOGY_STACK.md:14` |
| Google Benchmark, Instruments, Linux `perf`, optional Slurm access | Optional calibration and profiling tools; access and counter permissions are not established. | `07_TECHNOLOGY_STACK.md:15`, `13_HARDWARE_GUIDE.md:15` |
| Git and GitHub Actions | Planned review history and synthetic checks only. No evidence of a configured workflow here. | `07_TECHNOLOGY_STACK.md:16`, `14_REPOSITORY_STRUCTURE.md:32` |

**Internal dependencies** are the contracts in Section 4, particularly `decoder → registry → trace`, `trace → state → labels`, `earlier summaries → owners`, and `labels + observations → scorer`. The external market files are research inputs with separate access constraints, not software dependencies. The bibliography includes comparable projects, not imported libraries.

**Recommendation:** define a minimum toolchain and a small synthetic-only build first. Record exact resolved versions and hashes with each experiment. Keep optional capture, statistics and profiling tools out of the basic build. Require matching deterministic fixture digests across supported compilers before comparing performance; do not expect identical native timestamps.

## 6. Data flow and storage

### Intended input populations

| Input described in the blueprint | Permitted interpretation in the design | Evidence missing locally |
|---|---|---|
| Five LOBSTER depth-10 samples, June 21, 2012 | CSV mechanics, paired message/book row handling and synthetic cross-symbol tie order; not a full market workload. `04_DATASET_GUIDE.md:17` | Actual rows, initial state and cross-instrument wire order. |
| Eight Nasdaq ITCH archive dates in December 2025 | Primary exchange-time model. Fit Dec 8–10, tune Dec 11–12, refit Dec 8–12, evaluate Dec 16–18 once. `04_DATASET_GUIDE.md:25`, `12_EXPERIMENTAL_DESIGN.md:9` | End-to-end integrity, actual population and eligible version counts. |
| August 22, 2023 packet capture | Separate possible receiver-clock comparison on the **same** decoded records, not an additional December evaluation date. `04_DATASET_GUIDE.md:40`, `04_DATASET_GUIDE.md:44` | Complete initialization, capture sequence, clock quality and authorized use. |
| Authored tiny fixtures | Deterministic correctness cases and redistributable demonstration if authored and licensed. `04_DATASET_GUIDE.md:48` | Machine-readable inputs and expected-output files. |

### Proposed data-flow diagram

```mermaid
flowchart TD
    Raw[Input plus provenance] --> Check{Integrity and session verified?}
    Check -->|No| Reject[Record failure or quarantine affected scope]
    Check -->|Yes| Events[Ordered records with source ordinals]
    Events --> Deltas[Displayed mutations]
    Events --> Status[Session and trading state]
    Deltas --> Books[Orders and price totals]
    Books --> Group[Per-symbol effective-time groups]
    Status --> Group
    Group --> Eligible{Valid adjacent versions in one episode?}
    Eligible -->|No| Exclusions[Censor or record exclusion]
    Eligible -->|Yes| Versions[Version and successor IDs]
    Deltas --> Times[Finish rows for each run]
    Times --> Join{Complete unique join?}
    Versions --> Join
    Join -->|No| Reject
    Join -->|Yes| Ledger[Private per-version ledger]
    Ledger --> Counts[Per-day counts and paired differences]
    Ledger --> Evidence[Selected diagnostic examples]
    Exclusions --> Counts
    Evidence --> Review[Publication review]
    Counts --> Review
    Review --> Public[Permitted aggregates and synthetic examples]
```

### Logical data model, not an implemented schema

| Record | Required identity and fields | Consistency rule |
|---|---|---|
| Source and session | Source digest, session, source ordinal; preserve raw timestamp, effective time and optional packet identifiers | Ordinal is not the tracking number or an order ID. Preserve source order; record any clock adjustment. |
| Registry and job | Daily locate → venue/security; ordered event kind, order references, integer price ticks and quantity as applicable | Reset daily mappings. Reconcile all job and exempt control counts. Never represent absent time as zero. |
| Displayed book | Instrument plus live order ID → side, price, remaining shares; side and price → aggregate | Level totals must equal live order totals. Replace as a single transition. Apply reductions to original levels, not execution-price levels. |
| Price version | Session, instrument, episode, time convention, barrier ordinal, successor ordinal, exclusion status | Apply all state changes; no cross-episode deadline. Keep clock/grouping variant in identity. |
| Assignment and run | Owner table, training inputs, seed, worker count, configuration, service-vector and revision digests | No evaluation feature leakage. All paired runs use the same eligible population and permitted changes. |
| Observation | Run, source identity, worker, virtual or actual times and completeness flags | Keep simulated and machine rows distinct. Repeated trials need distinct run IDs. Match within a run before comparing runs. |
| Aggregates and receipts | Date, target, interval, placement, clock, counts, durations, failures and provenance | Reconcile denominators, report new harms and rescues separately, never replace missing data with a success. |

Sources: `06_SYSTEM_ARCHITECTURE.md:75`, `06_SYSTEM_ARCHITECTURE.md:76`, `06_SYSTEM_ARCHITECTURE.md:77`, `08_ORDER_BOOK_DESIGN.md:13`, `08_ORDER_BOOK_DESIGN.md:16`, `08_ORDER_BOOK_DESIGN.md:38`, `14_REPOSITORY_STRUCTURE.md:34`. Composite uniqueness constraints above are recommended interpretations of the fields, not database constraints found on disk.

**Planned storage:** streaming compressed input; memory-resident order/level maps and clocks; sparse workload summaries; bounded initialized windows; private version rows and aggregate CSVs. The pilot names `inventory.csv`, `buckets`, `versions`, `summary.csv`, `witnesses` and a decision memo (`05_PHASE_ZERO.md:38`). There is no implemented schema, database, migration system, network API or durable checkpoint format. Introducing a database is not a prerequisite.

**Boundary cases:** preserve pre-window state and any backlog, read far enough to establish the successor, and censor the last unresolved version. A missing side, halt or invalidating gap is not a new valid price. For cross-clock comparisons, compare common barrier **and successor** IDs and disclose the unmatched population (`03_RESEARCH_FORMULATION.md:11`, `03_RESEARCH_FORMULATION.md:13`, `05_PHASE_ZERO.md:12`).

## 7. Testing and reliability

**Actual test result:** no executable test files, runner configuration, CI results or coverage artifacts were present. No application test command was run. There is no pass rate or coverage percentage; neither “all passed” nor “0% coverage” follows from the evidence. Running an empty test discovery command would not validate this project.

### Checks performed in this review

| Read-only check | Observed result | What it does not establish |
|---|---|---|
| Original inventory, UTF-8 and content hashes | 22 readable original files, 22 distinct SHA-256 digests, no executable file | No inference about a separate checkout |
| ZIP CRC, entry names and bytes | 22 unique entries; CRC check clean; every name and payload matches the original tree | Not an authenticated upstream release |
| Local inline Markdown links | 84 occurrences resolved; README reaches 21 distinct other documents | Not external URL, rendering or citation verification |
| Markdown fences and tables | Three Mermaid and three text blocks in originals; no row-width discrepancies in the simple pipe-table check | No Mermaid renderer was available to check final layout |
| Explicit task dependencies | 64 unique task IDs; all 66 prerequisite references point to earlier rows | Does not resolve prerequisites embedded only in prose or missing evidence gates |
| Plan cross-check | 10 phase totals reconcile; 360 planned hours, 292 without P6/P8, 230 on the specified reduced path | Not measured effort or a feasibility guarantee |
| Numbered material | 7 decisions, 16 fixtures, 15 experiments, 19 risks and 25 bibliography keys with contiguous IDs in their series | Not executed checks or empirical findings |

### Planned testing pyramid and remaining gaps

| Layer | Specified work | Important addition or clarification |
|---|---|---|
| Unit | Framing, split reads, order transitions, timing equality, ownership; F1–F9 and F12–F16 cover multiple concepts (`15_TESTING_STRATEGY.md:7`, `15_TESTING_STRATEGY.md:26`). | Add byte-level golden records independent of the normalizer. Include an unchanged price at a halt and a depth-only edit following a tied price change. |
| Differential and property | Independent live-order scan, generated valid histories, invalid edits, explicit waiting list, clock invariants and tiny assignment enumeration (`15_TESTING_STRATEGY.md:27`, `15_TESTING_STRATEGY.md:28`, `15_TESTING_STRATEGY.md:29`). | Verify identical event keys and exclusions as well as numeric results. Include a case where total misses increase but the isolated-recoverable count falls. |
| Integration | Registry resets, initialized prefixes, trace equivalence and paired joins (`TASKS.md:27`, `TASKS.md:33`, `15_TESTING_STRATEGY.md:31`). | Split between tied jobs, between a version and its successor, and during a backlog. Compare against one uninterrupted pass. Reject repeated ordinals from another session when joining. |
| Concurrency | Ring full, wrap, stop, drain, race checks and serial transition comparison (`15_TESTING_STRATEGY.md:16`, `15_TESTING_STRATEGY.md:30`). | Force failure in only one placement; ensure its paired trial is flagged, not silently omitted from the failure comparison. |
| End to end | Synthetic CI and clean rerun are proposed (`14_REPOSITORY_STRUCTURE.md:32`, `TASKS.md:66`). | Require one complete raw fixture → normalized jobs → book → two maps → private ledger → permitted report, with a known digest and a rejected malformed counterpart. |
| Measurement | Separate release-mode harness, probe checks, matched trials and producer-lag reporting (`09_REPLAY_AND_CONCURRENCY.md:25`, `12_EXPERIMENTAL_DESIGN.md:31`). | Report timing uncertainty and late-at-dispatch fractions specifically for affected versions, not only global averages. |

F3 and F15 are particularly useful: two competitors can each appear sufficient to rescue the same version, or neither can suffice alone. Individual removal counts must not be summed as total interference (`10_INTERFERENCE_PROFILER.md:45`). F7 checks inherited delay, which a snapshot of current rivals can miss (`15_TESTING_STRATEGY.md:13`). These are review observations about the expected examples, not passed tests.

## 8. Performance and scalability

No throughput, latency, utilization, memory consumption or scalability measurements exist in the supplied material. The following are **analytical costs of the proposed algorithms**. Use `M` for jobs, `K` for instruments, `W` for workers, `L` for active price levels on a book, `Z` for nonempty instrument/bucket pairs, and `R` for placement runs; `N` remains the eligible-version denominator.

| Path | Expected cost and likely limit | Evidence and measurement priority |
|---|---|---|
| Decode and normalize | Linear in bytes plus records. Compressed sequential access makes a short midday window potentially expensive to initialize. | `05_PHASE_ZERO.md:12`, `06_SYSTEM_ARCHITECTURE.md:42`. Measure sustained decoded bytes/s and memory before forecasting a full day. |
| Displayed book | Expected constant-time order-ID lookup, worst case linear; ordered price update `O(log L)`. Memory tracks live orders and levels, not merely target count. | `08_ORDER_BOOK_DESIGN.md:23`, `08_ORDER_BOOK_DESIGN.md:27`. Measure allocation, rehashing, cache locality and peak live IDs before replacing containers. |
| Shared and own clocks | `O(M)` time per assignment, `O(K + W)` clock state excluding books and output. `R` full replays cost `O(RM)`; common isolated results may be reused only when inputs and service are identical. | `10_INTERFERENCE_PROFILER.md:14`. Measure ledger volume separately; materializing every observation can dominate working memory. |
| Simple packing | `O(K log K + KW)` after summary extraction. Fixed assignment preserves order but cannot split a hot key. | `11_PLACEMENT_ALGORITHMS.md:13`, `11_PLACEMENT_ALGORITHMS.md:18`. Compare against stable hash before adding a candidate. |
| Co-burst scoring | Expected `O(K log K + WZ)` with sparse lookups and `O(Z + K + W)` state as planned. Repeated bucket widths and placebo refits multiply the cost. | `11_PLACEMENT_ALGORITHMS.md:16`, `11_PLACEMENT_ALGORITHMS.md:37`, `12_EXPERIMENTAL_DESIGN.md:35`. Record `Z` and actual sparse-record footprint; use the specified restricted control if necessary. |
| Detailed attribution | Removing each of `k` rivals from a busy period of `b` jobs costs `O(kb)`; exhaustive coalition scoring grows exponentially. | `10_INTERFERENCE_PROFILER.md:38`, `10_INTERFERENCE_PROFILER.md:40`. Limit the number of examples, not the history required to explain each example. |
| Native workers | One producer and one bounded single-producer/single-consumer queue per worker. Dispatch, timer reads, output arrays, core placement and cache effects can dominate. | `09_REPLAY_AND_CONCURRENCY.md:7`, `09_REPLAY_AND_CONCURRENCY.md:19`, `09_REPLAY_AND_CONCURRENCY.md:21`. Measure null consumer and probe-off controls; track trial failures by map. |

**Capacity arithmetic, not measured consumption.** The eight compressed byte counts listed at `04_DATASET_GUIDE.md:25` through `04_DATASET_GUIDE.md:32` sum to 87,594,198,154 bytes. They need not all reside on disk simultaneously. The design's dense example is `23,400 seconds / 0.0001 seconds × 8,000 × 8 bytes = 14,976,000,000,000 bytes` before metadata. This supports sparse processing; it does not prove that a sparse representation fits the target machine (`13_HARDWARE_GUIDE.md:33`).

**Concurrency boundary.** Integer simulation does not require real-time pacing or threads. Native replay instead requires immutable jobs, a validated common clock, intended releases that do not move when processing falls behind, and safe publication and reclamation of ring slots. Queue-full trials are invalid under the proposed policy. An unbounded virtual FIFO can therefore model situations the bounded machine cannot sustain. Count those failures separately rather than comparing only the successful run subset (`09_REPLAY_AND_CONCURRENCY.md:5`, `09_REPLAY_AND_CONCURRENCY.md:13`, `09_REPLAY_AND_CONCURRENCY.md:19`).

## 9. Security analysis

**Verified scope:** local document contents and identical archived payloads only. A read-only pattern screen found no matches for common private-key headers, hosted service access-key IDs, GitHub/provider tokens, JWT-like values, bearer or URL credentials, obvious inline secret assignments or user-home paths. No secret values are reproduced. This is a limited negative result, not proof of secret absence. Git history, private settings and generated files were unavailable.

No authentication flow, service endpoint, authorization middleware, executable input parser, deployment configuration or resolved package inventory exists here. Consequently, there is **no verified application vulnerability, CVE determination or security pass**. Authentication mechanisms are not an inherent requirement for the proposed local offline tool. Relevant boundaries are file access, input handling and publication.

| Proposed boundary | Existing written control | Evidence required before relying on it |
|---|---|---|
| Data access and storage | Permission checks, private storage, transfer restrictions and positive publication list (`04_DATASET_GUIDE.md:52`, `13_HARDWARE_GUIDE.md:19`, `14_REPOSITORY_STRUCTURE.md:30`). | Document permitted uses and retention per source. Demonstrate that raw rows, paths, logs and reconstructible receipts cannot enter the public bundle. |
| Compressed or malformed files | Size checks, hash receipts, end-of-stream integrity, bounded record lengths and invalid-state rejection (`04_DATASET_GUIDE.md:53`, `08_ORDER_BOOK_DESIGN.md:7`, `08_ORDER_BOOK_DESIGN.md:19`). | Exercise expanded-byte, member-count and record limits as well as corrupt/truncated input. Keep incomplete results separate from valid runs. A locally computed hash alone does not authenticate the original source. |
| Data consistency | Reject invalid order references, over-reductions, bad quantities and unknown mutations (`08_ORDER_BOOK_DESIGN.md:38`). | Confirm rejected updates leave state unchanged and affected histories are not scored until trusted reinitialization. |
| Build and publication | Pinned dependencies, least-privilege CI, synthetic-only inputs and clean output manifests are proposed (`07_TECHNOLOGY_STACK.md:16`, `14_REPOSITORY_STRUCTURE.md:32`). | Inspect actual workflow permissions, lockfiles and publication contents once available. Do not expose credentials to fixture or untrusted input jobs. |

## 10. Development infrastructure

| Area | Observed | Proposed or still needed |
|---|---|---|
| Git and collaboration | No accessible `.git`, revision, branch, remote or commit history. No conclusions about authorship, churn, test removal, review practice or a clean working tree. | Task-sized history, real authorship and versioned schemas are intentions at `14_REPOSITORY_STRUCTURE.md:28`. The dated plan entry is not a Git commit. |
| Environment and build | No manifest, compiler configuration, environment file, CMake target or preset. | First native build is scheduled at `TASKS.md:15`; document the minimum supported compiler and Python versions with a clean build path. |
| CI/CD | No workflow files, job results or deploy pipeline. | Synthetic compiler matrix, sanitizers and malformed-input smoke checks at `14_REPOSITORY_STRUCTURE.md:32`; no performance claims from shared runners. |
| Containers and deployment | No Dockerfile, container manifest, hosted endpoint or installation package. | A container or hosted service is unnecessary for the stated offline scope. A reproducible local bundle is the relevant delivery target. |
| Reproduction | No frozen run, dataset checksum ledger, output digest or actual resource receipt. | `14_REPOSITORY_STRUCTURE.md:34` specifies environment, inputs, configuration and output provenance. Keep variable wall-clock metadata separate from deterministic hashes. |

### Backlog verification

The phase-hour arithmetic is internally consistent. The estimates are planning values, not labor already spent. `PROJECT_PLAN.md:19` excludes the packet extension; `PROJECT_PLAN.md:34` estimates 405 hours of availability. The 45-hour difference is a nominal allowance, not evidence the plan fits.

| Blueprint phase | Tasks | Planned hours | First task | Principal output, not present |
|---|---:|---:|---|---|
| P0 Pilot | 8 | 42 | `TASKS.md:7` | Access, screening and decision memo |
| P1 Decoder | 7 | 36 | `TASKS.md:15` | Native framing and inventory |
| P2 Book | 7 | 44 | `TASKS.md:22` | Oracle, state checks and calibration |
| P3 Simulation | 6 | 30 | `TASKS.md:29` | Deterministic timing and joins |
| P4 Attribution | 5 | 26 | `TASKS.md:35` | Isolated clocks and example receipts |
| P5 Placement | 7 | 32 | `TASKS.md:40` | Baselines and conditional candidate |
| P6 Native replay | 6 | 38 | `TASKS.md:47` | Optional paced workers |
| P7 Evaluation | 6 | 38 | `TASKS.md:53` | Locked comparison and analysis |
| P8 Hardware | 5 | 30 | `TASKS.md:59` | Optional transfer evidence |
| P9 Delivery | 7 | 44 | `TASKS.md:64` | Research report and reproducibility bundle |
| **Total** | **64** | **360** | `PROJECT_PLAN.md:34` | **Estimate only** |

The explicit prerequisite column is acyclic because every listed predecessor appears earlier. This does not make the plan semantically executable: the conditional full-route freeze and optional hardware appendix depend partly on prose. The reduced path, not simply the full plan minus hardware, also omits most placement, evaluation and reporting tasks (`PROJECT_PLAN.md:36`).

## 11. Technical debt and findings

These are **design and verification findings**, not observed software failures. Severity concerns the validity of the research or ability to deliver it. **Critical** means confirmed immediate severe harm or integrity loss; **High** can invalidate the primary result; **Medium** limits interpretation, repeatability or feasibility; **Low** is localized ambiguity or maintenance cost. Estimated implementation complexity: **S** = bounded rule or fixture; **M** = coordinated changes to multiple contracts and checks; **L** = new evidence path or cross-component validation. These are relative judgments, not time estimates.

### Critical

No Critical issue was established from the available documents. Missing source is a **scope blocker for a GitHub code audit**, not evidence of a critical defect in unseen software.

### High

| ID | Exact evidence and issue | Potential impact | Recommended resolution | Effort |
|---|---|---|---|---|
| H1 | `TASKS.md:12` allows a bound without books; `TASKS.md:28` calls for a calibrated pilot decision. Definitive deadline joining, own-only clocks and classification arrive at `TASKS.md:32`, `TASKS.md:35` and `TASKS.md:36`. `05_PHASE_ZERO.md:57` also requests replayed witnesses before advancing. | A route with only candidate counts has no eligible-version rate or verified witnesses at the requested gate. A second ad hoc scorer could silently disagree with the final one. | Let P0 establish access and a one-sided count screen; P2 establishes state and costs. Require a validated scorer and witnesses before the calibrated decision, or promote the same tested scorer earlier. Keep an explicit inconclusive path. | M |
| H2 | `05_PHASE_ZERO.md:33` restricts the pilot loop to valid changed prices; line 35 places pending-state discard inside it. `03_RESEARCH_FORMULATION.md:11` ends episodes on halts, missing sides and other boundaries even without a changed price. | A literal reading can carry a pre-halt quote into a later episode or retain an invalid successor. This changes both numerator and denominator. | Process control and invalidation events independently of price-change detection. Clear and count pending versions before establishing a new baseline. Exercise F11 and an unchanged-price restart. | S |
| H3 | `05_PHASE_ZERO.md:24` proposes discrete service costs; `05_PHASE_ZERO.md:50` requires the signal at adjacent low-cost settings. The definition at `03_RESEARCH_FORMULATION.md:24` makes `P` nonmonotonic in service cost. | A real but narrow modeled effect can be missed by the grid, or an isolated miss can be mistaken for an improvement at slower speeds. | Keep the grid as a diagnostic, not proof of absence. Predeclare the measured cost range and evaluate `E`, `I` and `P` together there. Treat unresolved range sensitivity as inconclusive. | M |
| H4 | `03_RESEARCH_FORMULATION.md:9` intentionally uses the final same-time book mutation as a barrier, even after a price has stabilized. `09_REPLAY_AND_CONCURRENCY.md:14` records mutation completion, not delivery to a downstream strategy. | A version can be classified as late under the group rule even though a per-mutation price reader could have observed it earlier. An unqualified user-visible latency claim would be unsupported. | Name the observer in every result. Preserve the specified primary rule and report paired first-stable vs last-mutation classifications, including counts of disagreements. Require an actual publication observation before a downstream claim. | M |
| H5 | `04_DATASET_GUIDE.md:36` says the primary stream lacks receiver timing and packet boundaries. `PROJECT_PLAN.md:19` excludes the packet audit from the budget, while `12_EXPERIMENTAL_DESIGN.md:29` includes X10. | An exchange-time result alone cannot establish receiver-clock ranking or actual packet-level interference. A missing extension could be mistaken for a passed robustness check. | Mark X10 explicitly conditional and unbudgeted. Limit the base conclusion to the exchange-time model. Require authorized same-record comparison, capture checks and unmatched counts before any receiver claim. | L |

### Medium

| ID | Exact evidence and issue | Potential impact | Recommended resolution | Effort |
|---|---|---|---|---|
| M1 | `05_PHASE_ZERO.md:12` retains full state only for targets; `09_REPLAY_AND_CONCURRENCY.md:7` requires initialized in-memory worker books, and `12_EXPERIMENTAL_DESIGN.md:11` calls for equal workloads. | Competitor service can be virtual in simulation, but counting rivals without their actual state cannot reproduce their native mutation cost, locality or allocation behavior. | Specify separate simulation and native manifests. Restore every instrument executed natively, or define a smaller matched population for both paths and restrict claims. | L |
| M2 | The excess-load objective at `11_PLACEMENT_ALGORITHMS.md:26` ignores ordering, carry and quote lifetimes, as the document itself notes. | Two placements can score equally while differing on user-relevant deadlines. A lower objective is not evidence of recovered versions. | Require exact FIFO comparisons against the locked simple baseline. Record zero-objective ties and a counterexample before authorizing further optimization. | S |
| M3 | `12_EXPERIMENTAL_DESIGN.md:9` selects bucket width on tuning outcomes. `12_EXPERIMENTAL_DESIGN.md:35` fixes width for shifted controls evaluated on validation days. | If the aligned fit selects its best width on those same days while the controls do not, the comparison can favor alignment due to selection alone. | Preselect a width independently for this diagnostic or repeat identical selection for each shifted fit. Keep the placebo exploratory and outside the final holdout. | M |
| M4 | `05_PHASE_ZERO.md:11` preselects ten outcomes but includes all competitors. `12_EXPERIMENTAL_DESIGN.md:39` protects sufficiently observed targets only. | Gains among scored names can coexist with harm to unscored names. A target-only comparison cannot establish service-wide fairness. | Report the scored share, excluded population and per-worker demand. Either score all eligible names or explicitly restrict the conclusion and add preselected non-target checks. | M |
| M5 | `09_REPLAY_AND_CONCURRENCY.md:19` invalidates queue-full trials. `12_EXPERIMENTAL_DESIGN.md:43` emphasizes valid pairs and records failed trials, but specifies no comparative failure criterion. | A placement that fails more often can look favorable on the subset of windows both configurations finish. | Predeclare attempted, failed, jointly valid and one-sided-failure counts. Do not endorse a map on latency alone when it loses comparable coverage. | S |
| M6 | `06_SYSTEM_ARCHITECTURE.md:75` scopes ordinal to feed, `06_SYSTEM_ARCHITECTURE.md:77` lists observations by run/ordinal, and `06_SYSTEM_ARCHITECTURE.md:79` shifts from job 401 to order 401 without specifying an order reference. | Confusing order identity with message identity or reusing ordinals across sessions can attach the wrong update, deadline or cancellation. | Define separate typed order references and source keys. Include feed/session identity directly or through a validated run binding. Test a cancellation whose message ordinal differs from its referenced order and two sessions with the same ordinal. | M |
| M7 | `05_PHASE_ZERO.md:26` checks aggregate block cost error; `09_REPLAY_AND_CONCURRENCY.md:14` measures service after queue pop and `09_REPLAY_AND_CONCURRENCY.md:25` proposes an overall producer-lag check. | Correct block totals can hide incorrect ordering of slow jobs. Aggregate producer statistics can miss the small set of very short-lived quotes driving the outcome. | Define which overhead belongs to service vs admission. Compare predicted and held-back blocks by type and burst, measure late-at-dispatch among affected versions, and report uncertain classifications. | M |
| M8 | `04_DATASET_GUIDE.md:53` requires a size cap and integrity checks. `08_ORDER_BOOK_DESIGN.md:7` bounds individual records; neither defines an expanded-stream or working-set limit. | An unexpectedly large but syntactically valid input could exhaust local resources before the run is usable. This is a design risk, not an observed vulnerability. | Set expanded-byte, live-state and output budgets; stop with an explicit incomplete-run receipt. Exercise a valid input just beyond each cap. | M |

### Low

| ID | Exact evidence and issue | Potential impact | Recommended resolution | Effort |
|---|---|---|---|---|
| L1 | `TASKS.md:53` lists P5-T03 as prerequisite but requires P5-T07 in full-route prose. `TASKS.md:67` similarly describes conditional hardware inclusion outside the dependency column. | A checklist or automated scheduler following the column alone can freeze or publish prematurely. | Add route-specific prerequisite fields and verify full, reduced and hardware-skipped paths independently. | S |
| L2 | `12_EXPERIMENTAL_DESIGN.md:21` lists six maps for X2, which decides whether to skip the optimizer. `TASKS.md:43` makes that decision before the candidate at `TASKS.md:44`. | A reader may implement the candidate solely to determine whether it should be implemented. | Define X2 as baseline-only and make the sixth policy conditional. Mark X3/X4 not applicable if the candidate is skipped. | S |
| L3 | `03_RESEARCH_FORMULATION.md:22` uses E for expiration, while `12_EXPERIMENTAL_DESIGN.md:15` uses E for the exchange clock. `05_PHASE_ZERO.md:38` lists terse summary fields. | Exported columns or figures can mix a clock label, indicator, count or normalized rate. | Use explicit names such as `clock_kind`, `expired_count`, `eligible_count` and `isolation_misses_per_10k`; retain short symbols only in equations. | S |

### Three diagnostic examples for future acceptance tests

All three are **derived examples invented for this review**, not observed market behavior or newly implemented tests.

1. **H3 — a signal between settings.** B then A arrive at 0 on the same idle worker, each costing `c` ns. A's successor arrives at 180 ns. Shared completion is `2c`, isolated completion is `c`. Thus `P=1` exactly when `90 <= c < 180`. Of 50, 100 and 300 ns, only 100 detects it. At 300 both versions of the computation miss; a fall in `P` does not mean better service. This challenges the decision rule, not the validity of its count upper bound for any fixed setting.
2. **H4 — a publication convention changes the label.** At one timestamp, a price mutation completes at 1 µs; a depth-only mutation in the same group completes at 6 µs. The next distinct price arrives at 4 µs. The group barrier misses, the first stable price does not. Both labels can be internally consistent for different consumers.
3. **M2 — identical proxy, different outcome.** Two 2 µs jobs arrive together in a 100 µs bucket, B before A. A's successor arrives after 3 µs. With two workers, assigning both jobs together gives A a 4 µs finish; separating them gives 2 µs. Both assignments incur zero excess-bucket penalty for these jobs. Keep the successor's service small enough that neither bucket overloads.

## 12. Project maturity assessment

**Overall: 2.4/10 for evidence delivered in the inspected snapshot.** This is not a prediction of future implementation quality. A zero means no inspectable evidence for the capability, not that unknown code is defective. Documentation is the only directly delivered product; the other categories are principally specifications.

**Method:** ten equally weighted categories. Use the highest supported anchor: **0** no assessable artifact for that capability; **2** explicit plan or controls only; **4** coherent, inspectable cross-component design with concrete interfaces and invariants; **6** usable artifact with partial verification; **8** comprehensive delivered artifact with repeatable checks and identified limitations; **10** independently reproduced, maintained evidence for the intended scope. For code quality and production readiness, style advice or a report outline is not a code or release artifact. No credit is awarded for unrun tests, hoped-for performance or an unseen repository.

| Category | Score | Supporting evidence and limit |
|---|---:|---|
| Architecture | 4/10 | Separate truth, model and machine paths; explicit interface table and invariants (`06_SYSTEM_ARCHITECTURE.md:38`, `10_INTERFERENCE_PROFILER.md:14`). No integrated build. |
| Code quality | 0/10 | No source to review. `14_REPOSITORY_STRUCTURE.md:26` prescribes a style but contains no implementation. |
| Maintainability | 2/10 | Boundary and change policies at `14_REPOSITORY_STRUCTURE.md:24` and `PROJECT_PLAN.md:40`; no observed maintenance history or automatic gate enforcement. |
| Testing | 2/10 | Six test layers and 16 planned scenarios (`15_TESTING_STRATEGY.md:3`, `15_TESTING_STRATEGY.md:26`), no executable suite. |
| Security | 2/10 | Specific private-data and CI policies (`14_REPOSITORY_STRUCTURE.md:30`, `14_REPOSITORY_STRUCTURE.md:32`); limited snapshot screen, no operational verification. |
| Performance | 2/10 | Calibration and instrumentation gates at `05_PHASE_ZERO.md:26` and `09_REPLAY_AND_CONCURRENCY.md:25`; no measured service or tail data. |
| Scalability | 2/10 | Sparse fallback and sizing worksheet (`11_PLACEMENT_ALGORITHMS.md:37`, `13_HARDWARE_GUIDE.md:33`); no measured capacity or worker scaling. |
| Documentation | 8/10 | Complete indexed set, source limitations, linked tasks and checked local references (`README.md:7`, `REFERENCES.md:40`). Conflicting gates and terminology prevent a higher score. |
| Developer experience | 2/10 | Guided learning and ordered tasks (`01_LEARNING_GUIDE.md:3`, `TASKS.md:7`); no runnable first exercise or clean setup. |
| Production readiness | 0/10 | No distributable tool or reproduction bundle. The project expressly targets research, not a deployed trading system (`PROJECT_PLAN.md:3`, `TASKS.md:70`). |

Calculation: `(4 + 0 + 2 + 2 + 2 + 2 + 2 + 8 + 2 + 0) / 10 = 2.4`. Reassess against a named revision once code exists. Do not use these evidence scores as comparative benchmark or security results.

## 13. Improvement roadmap

**Recommendations only.** These five review phases are not a renumbering of P0–P9. They describe the order in which evidence should become available. If a separate implementation exists, inspect that revision first and retire any recommendation it already satisfies. No development, release or repository initialization is implied by this report.

### Phase 1 — Critical fixes

No confirmed Critical defect was found. Resolve the following decision blockers before committing to an empirical conclusion.

| Priority and action | Depends on | Measurable completion criterion | Expected benefit |
|---|---|---|---|
| 1A. Establish the authoritative source and review scope. | Project owner or supplied checkout | Record repository and revision, or explicitly designate the documentation snapshot as the only deliverable. Identify input permissions separately. | Prevent auditing or publishing the wrong project. |
| 1B. Separate screening, cost calibration and actual outcome gates (H1, H3). | 1A | Every gate names its required evidence, owner task and outcome for insufficient data. A bound alone cannot produce a positive result. The 180 ns example is classified correctly. | Prevent a false positive or premature rejection. |
| 1C. Freeze observer, clock, invalidation and unit definitions (H2, H4, H5, L3). | 1A | A written ledger resolves unchanged-price halts, trailing depth changes, equality, absent successors and receiver-clock omissions. No ambiguous metric columns. | Establish a common answer before independent implementations. |

### Phase 2 — Structural improvements

| Priority and action | Depends on | Measurable completion criterion | Expected benefit |
|---|---|---|---|
| 2A. Specify the smallest complete interface set and typed IDs (M1, M6). | 1B–1C | One declared schema links source, session, order reference, job, version, run and placement. A simulator input contains no future successor field. State scope is explicit for each path. | Avoid invalid joins, look-ahead and mismatched workloads. |
| 2B. Make route conditions explicit (L1, L2). | 1B | A dependency walk of the full, reduced, candidate-skipped and native-skipped routes finds no missing input or premature freeze. | Make the backlog usable without implicit knowledge. |
| 2C. Define private storage and resource limits (M8). | 1A, 2A | Specify compressed, expanded, live-state and output limits; separate private diagnostics from allowed exports; define failure receipts. | Bound local resource use and reduce disclosure risk. |

### Phase 3 — Testing and reliability

| Priority and action | Depends on | Measurable completion criterion | Expected benefit |
|---|---|---|---|
| 3A. Establish an executable synthetic path, when authorized. | 2A–2C | A documented clean build runs a small end-to-end input and rejects a corrupt counterpart. All applicable F1–F16 expectations are linked to a test or explicit, justified deferral. | Give a contributor a verifiable entry point without licensed inputs. |
| 3B. Verify labels, clocks, carry and independence. | 3A | At least 100 generated small histories as specified at `15_TESTING_STRATEGY.md:27`; zero unexplained state or timing differences, identical split/full results, zero dedicated-worker `P`, and failed duplicate joins. | Expose silent state and timing corruption before scaling. |
| 3C. Rehearse the evaluation lock (M3, M4). | 3B | A deliberate change only to synthetic held-out outcomes leaves training artifacts unchanged. Shifted controls use the declared selection rule. Every target and exclusion reconciles. | Protect the meaning of the later comparison. |

### Phase 4 — Performance optimization

| Priority and action | Depends on | Measurable completion criterion | Expected benefit |
|---|---|---|---|
| 4A. Calibrate before choosing the outcome threshold (H3, M7). | 3B, authorized representative inputs | Record service and resource measurements on development inputs, held-back prediction error and uncertainty. Apply predeclared acceptance rules; label unsupported costs conditional. | Distinguish a workload effect from a chosen delay constant. |
| 4B. Measure fixed-resource baselines before a new rule (M2, M4). | 3C, 4A | Hash and a simple balanced map see identical eligible IDs and jobs. Report daily counts, rescues, harms and residual headroom. Skip the candidate if its prerequisites fail. | Preserve a useful result even when simple placement wins. |
| 4C. Optional native and receiver validation (H5, M1, M5, M7). | 4A–4B, verified hardware or capture access respectively | Native trials reconcile every attempted pair, failure, queue drain and state digest. Receiver tests report common and unmatched versions on one capture. Omitted paths remain explicitly unverified. | Bound claims about real timing without conflating clock domains. |

### Phase 5 — Production readiness

For this project, readiness means a **reproducible offline research tool**, not routing real orders or deploying a live service.

| Priority and action | Depends on | Measurable completion criterion | Expected benefit |
|---|---|---|---|
| 5A. Lock evidence and rerun the permitted scope. | 3C, 4B; 4C only for relevant claims | Frozen configuration, input and code digests; verified paired ledgers on each declared date; separate hardware and model tables; explicit inconclusive and omitted checks. | Keep final conclusions traceable to one declared experiment. |
| 5B. Review the reproduction bundle. | 5A | A second clean environment reproduces deterministic synthetic results. Inspect the actual dependency lock, workflows, history and allowed file list. Record failures, data rights, licensing and independent-review status. | Support a trustworthy handoff without redistributing restricted inputs. |

**Stop rule:** if lawful input, state integrity or timing evidence cannot support the intended study, publish no empirical placement conclusion. A scoped feasibility report or a result showing little recoverable interference is valid. Do not add artificial work, search held-out dates for a win or substitute native throughput for a deadline measurement.

## Appendix: reproducible inspection notes

**Snapshot identifiers.** The companion ZIP SHA-256 is `947ba2071a8d9eae74575369485108dda14387b38d9a281ccd2c5f49092db428`. The SHA-256 of the **concatenated original Markdown bytes** in ascending filename order, with no added separators, is `9662fed0f58526d200d9286e5c46d92940fb0741f510af7add57baadef8c7f34`. This second digest is a content cross-check, not a Git tree ID or filename authentication. The independent ZIP comparison also checked names and each payload individually.

Read-only reproduction commands from the parent of `TickTangle/`, for the reviewed layout:

```sh
find TickTangle -type f ! -name STRUCTURAL_REPORT.md -print | LC_ALL=C sort
find TickTangle -type l -print
git --no-optional-locks -C TickTangle rev-parse --show-toplevel
git --no-optional-locks -C TickTangle log -1 --format='%h %s'
git --no-optional-locks -C TickTangle remote
unzip -tq TickTangle-Blueprint.zip
unzip -Z -1 TickTangle-Blueprint.zip
shasum -a 256 TickTangle-Blueprint.zip
find TickTangle -type f -name '*.md' ! -name STRUCTURAL_REPORT.md -print | LC_ALL=C sort | xargs cat | shasum -a 256
```

The Git queries returned “not a git repository” for this snapshot. That is not a clean status or a zero-commit history. The final pipeline assumes the simple filenames shown in the tree. Additional in-memory checks used the standard library to compare ZIP members, resolve relative inline links, count distinct keys, parse the prerequisite column and sum task hours by route. The credential screen checked patterns without printing matching values. These inspection checks are distinct from any future application suite.

**Change boundary:** the requested report is the only new project file. The original documents and companion archive were not edited or repackaged. No dependency installation, project initialization, dataset acquisition, build, commit, push or publication was performed.
