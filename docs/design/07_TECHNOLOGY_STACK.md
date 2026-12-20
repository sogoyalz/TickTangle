# 07 · Use the least machinery that answers the question

Stack decisions for later development, not installation instructions for this research phase. [Primary manuals S10–S14](REFERENCES.md).

|Need|Default and timing|Alternative / reason to wait|
|---|---|---|
|Learn and check|Python 3 standard library for pilot CSV, slow independent oracle, config validation and hand calculations|Never use Python interpreter throughput as C++ market service time.|
|Scale the stream|C++20 for bounded decoder, book, integer simulator, hot replay and compact counters. Use spans, RAII, fixed-width integers, ownership and explicit errors.|C++23 optional conveniences do not justify a newer library requirement. No Python crossing per job.|
|Build|CMake targets, CTest, named presets. Ninja preferred incremental backend. Apple Clang locally, GCC and Clang on Linux. Record exact versions.|Make backend acceptable. No IDE-only settings. Portable baseline before machine-specific optimizations.|
|Compression|Platform zlib gzip stream, validate trailer and complete consumption.|Zstandard and a maintained offline capture reader only for packet extension. No raw network stack.|
|Structures|Standard containers first, immutable job indices, vector-backed logs.|Custom pool or cache-optimized map only after measured hotspot, equivalence tests and before/after memory budget.|
|Analysis|NumPy for arrays/quantiles and seeded draws, Matplotlib for static plots. Python handles assignments unless scale forces a rewrite.|CSV for tiny outputs. PyArrow + Parquet for compact typed event tables only if needed. Polars lazy scans or DuckDB SQL for oversized joins, not both. pandas fine when memory measured. SciPy if a validated statistical procedure needs it. Jupyter for exploration, never sole execution path.|
|Tests|GoogleTest + CTest; Python unittest and a seeded valid-history generator. Catch2 is a reasonable single replacement.|Property tests via Hypothesis optional for shrinking; do not introduce simultaneous frameworks. Fuzz bounded decoder with Clang libFuzzer after golden cases.|
|Diagnostics|ASan + UBSan debug job for memory/undefined behavior; separate TSan job on supported runtime. Warnings enabled, assertions in checks.|Sanitizers perturb timings and cannot prove absence of races. Never publish instrumented throughput as release performance.|
|Measurements|Native monotonic clock, offline fixed-rate harness, optional Google Benchmark for isolated block costs. Instruments on Mac; perf on authorized Linux nodes.|Flame graphs locate sampled CPU hotspots, not queue causality. Record sampling bias and lost samples. Hardware counters require permissions.|
|Repeatability|Git, versioned configs, dependency pins with hashes, local receipts, synthetic CI on GitHub Actions.|No licensed downloads or trustworthy latency comparisons on hosted CI. Avoid secrets, unpinned installer scripts and arbitrary binary dependencies.|

Prefer a CLI that consumes files and emits versioned records. No bindings, distributed queues, mutable database, service framework, dashboard, prediction model, Kafka, Redis or Kubernetes. Bounded static inputs and reproducible reruns need none of them. Spend the complexity budget on a checkable reference first. Defaults change only via a dated decision in [the master plan](../../PROJECT_PLAN.md).
