# TickTangle · master plan

**Single source of truth · design v0.1 · 13 December 2026 · research stage only.** No implementation or empirical results. Owner: one student. Objective: an auditable deadline-interference study by **August 31, 2027**, not a trading system. Use [TASKS](docs/design/TASKS.md) for individual estimates and finish tests, [README](README.md) for the map. If design notes conflict with this plan, reconcile them here before development. Record scope changes with date, evidence, version and consequences; never silently move test dates or thresholds.

## Decision record

|ID|Choice and why|Reopen only if|
|---|---|---|
|A1|One Nasdaq feed; shared service must process every supported displayed-book job. Single-symbol client filtering is an explicit alternative.|A second feed has verified alignment and clear research value.|
|A2|Ordered ITCH identity plus price-level totals, no matching, per-order priority or strategy. Price-pair versions at final distinct-time barriers, censored at episode ends.|The report adds a clearly separated endpoint. See [contract](docs/design/03_RESEARCH_FORMULATION.md).|
|A3|Exchange-time conditional simulation first. Receiver audit on identical packet records only, never inter-day clock substitution.|Complete authorized capture and intact session state are verified.|
|A4|Fixed-service FIFO and paired own-symbol clocks before threads. Primary measure: isolation-recoverable misses per 10,000. Independent serial labels never drive replay.|A second model provides a falsifiable robustness check.|
|A5|C++20 streaming and hot path, Python oracle and analysis. Single dispatcher, one writer per symbol, static daily maps, bounded SPSC if native work proceeds.|A measured bottleneck merits a new bounded study, not mid-experiment surgery.|
|A6|Two workers primary; hash, random, count, CPU, individual peak, then co-burst. Train/tune/freeze as [experiment contract](12_EXPERIMENTAL_DESIGN.md); no best-seed selection.|Low headroom ends candidate development. Retain baselines and label X3/X4 not applicable.|
|A7|No release of data without permission. Self-authored fixtures, reproducible receipts, opportunity-level proof. Hardware, packet and economic claims strictly limited.|Written authorization and independently validated additional evidence.|

## Route and workload

**P0 → P1 → P2 → P3 → P4 → P5 → P7 → P9**. P6 branches after P4; P8 needs P6 and a frozen experimental protocol. Optional hardware does not block a model-only P9. Phase IDs deliberately differ from the proposal so attribution precedes concurrency. The optional packet audit is a separate extension **not** in the 360 hours. Do not quietly add it to P8.

|Phase / dates, inclusive|Hours|Learn → objective / principal future output|Exit gate and decision|
|---|---:|---|---|
|P0 · Dec 14–Jan 10|42|Order books, timing, CSV → `pilot/decision.md`|[Phase Zero](05_PHASE_ZERO.md). Insufficient pilot ≠ negative finding. Allow calibration-only pass if evidence warrants; stop for unusable data.|
|P1 · Jan 11–Feb 7|36|C++ ownership, endian, buffers → `src/decoder`, registry and tests|Golden values and truncation handling, valid input inventory. Block on unknown records, not a speculative parser fix.|
|P2 · Feb 8–Mar 14|44|Maps, order semantics, timing → `src/orderbook`, `python/oracle`, cost receipt|Independent agreement, full target prefixes and calibrated floor. If intrinsic or unmeasurable, report feasibility, skip placement.|
|P3 · Mar 15–Apr 11|30|Recurrences, units and reference grouping → `src/simulation`|All timing fixtures, deterministic results and no deadline leakage. No window reset bias.|
|P4 · Apr 12–May 9|26|Counterfactuals and overlap → `src/attribution`, witness report|Reconstruct ten receipts if available, or all if fewer. Run MVP checkpoint before finals; no unproved attribution.|
|P5 · May 10–May 30|32|Scheduling and sparse demand → `python/placement`, frozen owners|Baselines first. Skip candidate on residual gate; no training from held-out results.|
|P6 · May 31–Jun 20|38|Acquire/release, pacing, instrumentation → `src/replay`|Optional. Correct drain and state, bounded producer lag; if unsafe use model only.|
|P7 · Jun 21–Jul 11|38|Paired designs, inference → `experiments/`, private daily tables|Freeze before exposure, reproduce primary tables, report harm and detection limits. No retrospective win hunting.|
|P8 · Jul 12–Aug 8|30|Profiling, noise and affinity → hardware appendix|Optional. Pass [native gates](docs/design/09_REPLAY_AND_CONCURRENCY.md) or document transfer as unknown. No synthetic speed claim.|
|P9 · Aug 9–29|44|Technical writing, evidentiary review → `docs/report`, synthetic demo|Clean rerun, release inventory, report and explanations. Aug 30–31 reserved for handoff.|

**Budget:** 360 estimated hands-on hours, not a guarantee. 11 h/week over winter break; 8–10 through spring, 5–7 in exam weeks by moving slack, 12–15 in summer. At 11 × 4 + 9 × 17 + 13 × 16 = 405 h there are ~45 h of contingency, not spare features. Transfers and unattended compute are additional elapsed time. Request sponsorship in P0 and reconfirm by May. Do not spend a semester waiting on hardware.

**Reduced routes:** P0–4 plus P5-T01–03, P7-T01–03 and P9-T01–03 is a ~230-hour model-only portfolio. Replace the candidate contrast with count or CPU vs fixed hash, freeze the reduced protocol and explicitly omit unsupported claims. P0–5 + P7 + P9 without P6/P8 is 292 h. For the latter report no hardware validation. If the first pilot fails, deliver a short audit of why, not a premature 360-hour commitment. Stop adding features August 8 even if an interesting side question emerges.

## Weekly control loop

Find the first incomplete applicable task with all prerequisites met. Write its failing fixture or expected evidence first. At the end of a session record actual hours, artifact path, revision, result and next block. Mark complete only after its definition of done; mark omitted optional work **skipped with reason**, not passed. At each phase boundary compare remaining hours with available weeks, update this log before expanding scope and review [risks](docs/design/16_RISK_REGISTER.md). Publication is a student decision after review, not automatic upload.

|Date|Decision|Evidence|Change|
|---|---|---|---|
|2026-12-13|Blueprint only|Public sources and bounded metadata checks|No development authorized; first future task P0-T01.|
