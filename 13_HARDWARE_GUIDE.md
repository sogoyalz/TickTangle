# 13 · Hardware: prove only what the machine can show

The student reports an Apple Silicon M5 MacBook. Core counts, RAM, SSD free space and specific model are **not assumed**. Check System Information and Activity Monitor before budgeting. [Sources S11–S13](REFERENCES.md).

## Three viable plans

|Plan|Access and work|Valid conclusion|Boundary|
|---|---|---|---|
|A · existing Mac, $0 incremental|Native arm64 build, tests, stream reduction, logical simulation, exploratory pacing|Exact model results and conditional local behavior|No fixed P-core tenancy or production HFT claims|
|B · borrowed Linux workstation first|Ask a lab or club for a quiet Linux host. If paid, set a hard total cap before booking; obtain permission for data transfer. VM only for compile/CI checks.|Portability and controlled comparisons if physical isolation verified|Guest pinning does not exclude host contention, descheduling, noisy neighbors, virtual clocks or virtual NIC batching|
|C · sponsored university node|Obtain explicit allocation, physical core binding, counter policy and uncontended time by agreement|Repeated hardware-specific tail and transfer analysis|Not an exchange colocation measurement. A scheduled node is not automatically exclusive.|

### Texas Tech route

[HPCC eligibility](https://www.depts.ttu.edu/hpcc/accounts/index.php) lists no-charge access with TTU faculty sponsorship for undergraduates. [Request form](https://www.depts.ttu.edu/hpcc/accounts/hpcc_new_account_req.php) requires an eRaider and sponsor. [User guides](https://www.depts.ttu.edu/hpcc/userguides/index.php) direct computational work to Slurm compute jobs. No account, faculty commitment, node type, privilege, storage quota or exclusive allocation has been confirmed.

Ask a systems professor: “Would you sponsor a short reproducible market-data replay study? It needs CPU only, no live network. Could we request one quiet node for repeated short runs, at least five physical cores for four workers plus one producer, and check permitted affinity and perf events? I can begin with synthetic data.” Ask support about sharing, physical topology, maximum wall time, local scratch, purge rules, authorized transfers and accepted binding options. Never benchmark on a login node, disable protections or change shared machine settings. If exclusivity is denied, use HPCC for batch simulation, not decisive tail claims.

The TTU account form warns that HPCC storage is not certified for sensitive, regulated or restricted information. Do not transfer licensed feeds or derived traces without provider permission and campus confirmation that this use and storage are permitted. Synthetic inputs are the safe starting point.

## Apple practices

- ARM64 builds, no Rosetta; verify executable architecture. Do not assume x86 memory ordering or use an x86 timestamp counter. Efficiency and performance cores have different capacity. Quality of service influences scheduling; do not treat affinity tags as Linux pinning. Record scheduling changes in Instruments if available.
- Try Time Profiler and System Trace; inspect CPU Counters availability locally with a small known workload. Hardware events, privileges, OS and chip support vary. If counters unavailable, report that, not invented cache-miss rates. Never equate sampled CPU time with wall latency.
- Plug in, fix power mode, pause discretionary background work, leave cooling unobstructed. Run short alternating pairs; compare start/end reference workload. Record thermal warnings, memory pressure, swap, background activity and timer minimum positive increment, not just nominal ns units. Disclose drift and interruptions. Do not delete long delays that make results look bad.

## Linux escalation checklist

Record kernel, CPU model, SMT siblings, allowed cpuset, NUMA nodes, governors and compiler. Use separate physical cores for producer and workers within the authorized mask; verify placement after launch. Keep siblings idle when permitted. On multi-socket systems start in one NUMA node, first-touch worker memory locally, document allocation. Retain context switch, migration, cycle, instruction and cache statistics only for supported, permitted counters. Note multiplexing. Compare unprofiled pairs first. Record interrupts and host co-tenancy if observable. No root requirement. See [pacing gates](09_REPLAY_AND_CONCURRENCY.md).

## Sizing worksheet

Before a full day measure live order count, actual per-entry footprint, resident memory, peak allocations, output compression and jobs/second on a prefix. Budget `peak live orders × measured bytes/order + levels + W × ring capacity × slot bytes + jobs in window × (job bytes + stamps) + runtime buffers`. Example only: 5M resident orders × 80 bytes ≈400 MB before levels; 10M jobs × (48+32) bytes ≈800 MB. A dense 6.5-hour day at 100 µs for 8,000 keys and 8-byte cells would take **~15 TB**. Stream sparse buckets, cap pilot windows, leave headroom for OS and avoid swap. Keep raw gzip plus one day's derived data, not expanded copies. If fewer than 30 GB free, start only with CSV and reassess. Never shorten warm-up merely to fit RAM.
