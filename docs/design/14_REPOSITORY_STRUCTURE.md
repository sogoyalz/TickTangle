# 14 · Proposed repository, not a scaffold

Only the research documents exist here. If development is approved, keep [PROJECT_PLAN.md](../../PROJECT_PLAN.md), [TASKS.md](TASKS.md), a navigable README and a chosen code license at the root. These are future paths, not promises of working commands.

```text
TickTangle/
  CMakeLists.txt, CMakePresets.json    target graph, portable build modes
  include/ticktangle/                  small public contracts, units, IDs
  src/{decoder,orderbook,trace}/       bytes → immutable jobs → displayed state
  src/{simulation,attribution}/        logical clocks, isolated interventions
  src/{replay,instrumentation}/        optional native workers, timings
  apps/                                thin decode, simulate and replay CLIs
  python/{oracle,analysis,placement}/  independent truth, statistics, static plans
  tests/{unit,fixtures,integration}/   synthetic cases and expected ledgers
  benchmarks/                          component harness, not correctness tests
  configs/                             versioned input schemas and presets
  experiments/                         frozen protocols, run instructions, seed lists
  scripts/                             small launchers; no hidden analysis logic
  data/, results/                      local ignored paths, preferably outside checkout
  docs/                                linked design notes, decision log, report
  .github/workflows/                   synthetic tests, build and hygiene only
```

**Boundaries:** job types depend on no backend. Decoder knows neither book nor timing. Book owns no clock. Simulator consumes cost records, not native timings implicitly. Placement reads permitted historical features and emits maps; workers read maps only. Reference labels flow only to offline scoring. CLIs own I/O, exit statuses, error context and schema checks. Avoid multiple implementations of ordinary production logic; the independent small oracle deliberately uses a different representation.

**Style:** `snake_case` paths/functions, `PascalCase` types, explicit `_ns`, `_ticks`, `_bytes` and `_qty`; no untyped price doubles. Prefer RAII, value semantics, read-only views with documented lifetimes and checked boundary conversions. One formatter configuration per language. Document preconditions and ownership. Name tests by condition and expected outcome. No undefined behavior for speed.

**History:** one reviewable change per task with test or evidence, e.g. `P2-T03: reject over-cancels before mutating levels`. Preserve real authorship. Do not rewrite unfavorable results. Separate refactors from measurements. Use 0.x milestones while schemas evolve, independently version trace/config schemas and freeze report versions with immutable manifests. A release label is not a quality guarantee.

**Private by default:** deny-list local data, archives, build directories, profiles, logs, secrets, machine paths and generated rows; also use a positive publication file list. Inspect staged contents and history before making anything public. Git LFS does not confer a data license. Publish self-authored fixtures, acquisition instructions and permitted aggregates only. Do not commit credentials or contact/account details.

**CI:** clean Linux Clang/GCC builds and tests, Mac compile if available, separate sanitizer checks, Python oracle, malformed-input tests, tiny end-to-end fixture, schema validation and link check. Pin external actions and dependencies; use minimum permissions. No live data, uploads of private logs or performance gates on shared runners. Require fixture equivalence across compilers before merging. Document prerequisites, intended output, elapsed-resource estimates, known failures and a no-market-data walkthrough.

**Run receipt:** experiment ID, UTC run date and session timezone, clean revision or patch hash, compiler/options and dependency lock, platform and core mapping, input hashes and provenance, masks and windows, service vector ID, owner map hash, frozen split/seed, clock and tie policy, buffer and warm-up, probe mode, counts, exclusions, invalidations, output digests. Immutable per-run folder. Sort outputs canonically; do not include wall-clock creation dates in deterministic result digests. Keep machine metrics separate and never demand byte-identical wall times.
