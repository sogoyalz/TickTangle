# TickTangle status

## Current release · 28 December 2026

**The engine and public demo are complete for their intended scope.** That scope is an ITCH 5.0 order book engine, a queue simulator, multithreaded replay and a browser demo on generated data.

- The [demo](https://ticktangle.vercel.app/) is live. Its seven tabs and playback were checked in Chromium and WebKit at phone and desktop widths.
- A fresh clone builds without warnings and passes all 36 native tests on macOS. CI builds with GCC and Clang on Linux.
- The code is available under the [MIT License](../LICENSE).

The larger market study is future work. It needs authorized data and controlled hardware, and the demo does not depend on it. The assessment below tracks that original research plan.

## Research plan assessment · 19 December 2026

This section covers work through Phase 24.

**The offline replay application works. The original plan is 76.6% implemented by task credit, with 34 of 64 tasks strictly verified.** These figures come from the last full review of the original requirements at Phase 13. Later work is documented below without silently changing those scores. The project has no fixed percentage scale for the later product features.

## What someone can use today

1. [Open the workspace](../website/index.html) locally or run `python3 -B website/bundle.py` and open `build/TickTangle.html`. The demo uses generated sessions. No market account is required.
2. Inspect displayed orders, depth, executions and individual wire messages. Follow a message from the feed into replay. Import a small compatible local file. The browser has limits of 3 MiB after decompression, 50,000 messages and 1,024 instruments. Use the native tools for full archives.
3. Compare shared-worker processing against an instrument running alone. The dashboard groups activity by time, instrument and worker. A recoverable miss means the isolated model finished in time while the shared model did not. It does not imply a trade or monetary loss.
4. Press G to jump to a message or session time. Save up to 12 positions in memory. Press L to repeat a range. The loop visits each message, including timestamps shared by multiple events. At 1× it targets four messages per second. Ordinary playback follows recorded time. The dashboard continues to summarize the loaded session or clip.
5. Use the [workspace guide](../tools/WORKSPACE.md) for synthetic checks and the [separate analysis build](../research/README.md) for the native analysis executables. Market archives, fitted assignments, historical outputs and private HTML bundles are excluded.

## How completion is counted

The original plan assigned 360 hours across 64 packages. Planned hours measure task weight, not elapsed work or a delivery estimate. Implementation gives full credit to 34 verified and 3 implemented but unverified tasks, half credit to 24 partial tasks and zero to 3 deferred tasks. That yields 49 task equivalents out of 64. Strict verification counts only the 34 accepted tasks. The remaining 30 need evidence, engineering or a decision.

| Scope | Implementation | Strict acceptance | By planned effort, built / accepted |
|---|---:|---:|---:|
| Original 64 | 76.6% | 34/64 (53.1%) | 74.3% / 50.6% |
| Historical reduced route | 82.4% | 32/54 (59.3%) | 80.8% / 57.3% |
| Evidence requirements | 53.3% | 1/15 (6.7%) | 53.5% / 7.0% |
| Warsaw extension | 100% | 9/9 | No hour weights |

The reduced route and evidence requirements overlap the main plan. Warsaw is separate. The Warsaw count covers software acceptance only. A prospective placement benefit on untouched dates remains unverified. The original December 15 audit recorded 59.8% implementation and 37.5% acceptance. The intermediate repair review recorded 67.2% and 48.4%. Use the same denominator when comparing these checkpoints.

## Original work by area

| Area | Verified | Implemented, unverified | Partial | Deferred |
|---|---:|---:|---:|---:|
| P0 Pilot and permissions | 0 | 3 | 5 | 0 |
| P1 Feed decoder and inventory | 7 | 0 | 0 | 0 |
| P2 Book reconstruction and calibration | 6 | 0 | 1 | 0 |
| P3 Replay and FIFO model | 6 | 0 | 0 | 0 |
| P4 Attribution | 4 | 0 | 1 | 0 |
| P5 Placement | 4 | 0 | 3 | 0 |
| P6 Native replay | 4 | 0 | 2 | 0 |
| P7 Evaluation | 0 | 0 | 6 | 0 |
| P8 Hardware | 1 | 0 | 1 | 3 |
| P9 Reporting and release | 2 | 0 | 5 | 0 |

The P8 acceptance reflects a documented decision to limit the hardware claim. It does not certify core isolation. These are the original work-package numbers. Later product phase numbers follow a separate sequence.

## Work since the last scored review

- **Phases 14–17.** Added placement controls, checked native timing and probe overhead, examined initialization and calibration stability, and expanded replay profiling across instrument counts. The modeled service cost remains an assumption. Native transfer is unqualified.
- **Phases 18–20.** Added session summaries, historical minute navigation and checkpoint-based replay of bounded windows. The public source includes the viewer. The synthetic build carries no historical payload.
- **Phases 21–22.** Added bounded decompression, checkpoint validation, cancellation of obsolete loads, recovery from bad imports, atomic HTML replacement, touch controls and cross-engine tests.
- **Phases 23–24.** Added exact message and nanosecond navigation, temporary bookmarks and repeat playback. The browser tests exercise invalid bounds, duplicate timestamps, reverse wrapping, feed navigation and leaving a loop.

## What the checks establish

The Phase 24 local run passed 36 main CTest cases, 16 Python tests in three additional suites and the JavaScript checks. Chromium and WebKit exercised the source and standalone app, including simulated touch. The separate analysis build passed eight synthetic tests. Test counts describe execution, not coverage or market validity. A WebKit process closed during earlier concurrent testing. Sequential reruns passed without establishing the cause. Physical devices, Safari itself and Firefox remain unverified.

## Remaining work in priority order

1. **Product reliability.** Reproduce the concurrent browser interruption, run a physical-device pass and independently test installation and recovery from a fresh checkout. Verify every supported browser before expanding compatibility claims.
2. **Release.** The code license was added on 28 December. Review redistribution rights, attribution and dependencies. Freeze a reproducible synthetic release and have another person follow the instructions. A source push alone does not close these tasks.
3. **Evaluation.** Retain the original rejection records. Separate exploratory reruns from the fixed comparison. Any new decision requires a prospective rule, authorized unseen data, matched identities and complete sensitivity and harm checks. A favorable aggregate cannot repair a failed date.
4. **Native performance.** Separate probe effects from throughput, verify the initial queue state, repeat on controlled hardware and qualify producer lag before reporting tails. Keep modeled time distinct from observed latency.
5. **Original pilot.** Close receipt, precision and rights checks and record the outstanding gate decision. A paper is optional for using the software. Historical reporting tasks remain visible to preserve the original accounting.

No production trading, profitability, exchange-wide benefit or independently replicated hardware claim follows from these checks.

## Original task register

The following rows reproduce the last scored classifications.

| ID | Requirement | Classification |
|---|---|---|
| P0-T01 | Draw bid/ask after each example mutation and compute F1–F8 by hand | Implemented, unverified |
| P0-T02 | Check data rights, storage, TTU sponsor and measurement scope | Partial |
| P0-T03 | Freeze pilot choices and create the tiny CSV receipt | Implemented, unverified |
| P0-T04 | Merge five depth-10 streams; derive price lifetimes | Partial |
| P0-T05 | Calculate shared and own finishes for hand traces then CSV | Implemented, unverified |
| P0-T06 | Time raw prefix; reduce Dec 8 first, then Dec 9 if tractable | Partial |
| P0-T07 | Compare locked hash, count and peak at 1× over cost grid | Partial |
| P0-T08 | Inspect witnesses and sign the gate decision | Partial |
| P1-T01 | Create portable build presets and tiny fixture test target after approval | Verified |
| P1-T02 | Read exact lengths and bounded bodies over split buffers | Verified |
| P1-T03 | Decode type, locate, tracking and six-byte timestamp | Verified |
| P1-T04 | Map R, H and S within daily session | Verified |
| P1-T05 | Decode A/F/E/C/X/D/U into canonical fields | Verified |
| P1-T06 | Classify admin/trade types, add gzip integrity checks | Verified |
| P1-T07 | Reconcile inventory and add synthetic CI/fuzz smoke | Verified |
| P2-T01 | Author independent scan oracle for tiny histories | Verified |
| P2-T02 | Add live order map, price levels and both add variants | Verified |
| P2-T03 | Implement all reductions and price-different executions | Verified |
| P2-T04 | Replace order atomically and separate print events | Verified |
| P2-T05 | Group versions, boundaries, halts and exclusions | Verified |
| P2-T06 | Differentially test histories and initialized feed prefixes | Verified |
| P2-T07 | Time native service blocks and revisit pilot gate | Partial |
| P3-T01 | Define immutable ordered trace and effective clock | Verified |
| P3-T02 | Advance integer FIFO clocks and record barrier IDs | Verified |
| P3-T03 | Implement explicit waiting-list check for small traces | Verified |
| P3-T04 | Join offline deadlines and score lifetime metrics | Verified |
| P3-T05 | Reconcile window warm-up and session carry | Verified |
| P3-T06 | Lock canonical receipts and rerun deterministic suite | Verified |
| P4-T01 | Add one own-only clock per symbol | Verified |
| P4-T02 | Compute Δ, P, I and timing bands | Partial |
| P4-T03 | Trace busy period back to idle and list residual work | Verified |
| P4-T04 | Remove selected rivals with unchanged timing | Verified |
| P4-T05 | Audit examples and freeze MVP profiler | Verified |
| P5-T01 | Persist stable hash and repeatable random maps | Verified |
| P5-T02 | Aggregate train-only counts and service work | Verified |
| P5-T03 | Greedily pack counts and CPU costs | Verified |
| P5-T04 | Compute sparse individual peaks and inspect headroom | Partial |
| P5-T05 | Implement incremental excess-work candidate | Verified |
| P5-T06 | Evaluate time shifts, offsets and h on development dates | Partial |
| P5-T07 | Refit and lock all permitted maps | Partial |
| P6-T01 | Prepare initialized RAM windows and monotonic clock probe | Partial |
| P6-T02 | Specify SPSC ownership and test full/empty/wrap | Verified |
| P6-T03 | Attach single-writer book workers and drain barrier | Verified |
| P6-T04 | Pace one immutable due schedule and record lag | Verified |
| P6-T05 | Bound timestamp arrays and handle dropped/invalid trials | Verified |
| P6-T06 | Exercise sanitizers and warmed development pairs | Partial |
| P7-T01 | Freeze analysis, endpoint, masks, assignment and scope | Partial |
| P7-T02 | Run locked future dates and validate joins | Partial |
| P7-T03 | Compute paired primary estimate and harms | Partial |
| P7-T04 | Execute declared cost, worker and universe sensitivities | Partial |
| P7-T05 | Evaluate block stability, uncertainty and tail coverage | Partial |
| P7-T06 | Independently regenerate figures and tables | Partial |
| P8-T01 | Verify permitted topology, isolation and counter access | Verified |
| P8-T02 | Check null consumer and off/sampled/full probes | Partial |
| P8-T03 | Run alternating matched pairs on preselected windows | Deferred |
| P8-T04 | Compare machine vs model ranking and residuals | Deferred |
| P8-T05 | Repeat after cooldown or on permitted second environment | Deferred |
| P9-T01 | Draft short report from primary evidence and limitations | Partial |
| P9-T02 | Prepare synthetic F2/F3/F4 demonstration | Verified |
| P9-T03 | Audit data rights, rerun instructions and attribution | Partial |
| P9-T04 | Integrate sensitivities and optional machine appendix | Partial |
| P9-T05 | Ask a peer to rerun from scratch and track objections | Partial |
| P9-T06 | Prepare interview and résumé evidence links | Verified |
| P9-T07 | Freeze reproducibility bundle and final scope | Partial |
