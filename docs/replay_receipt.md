# Deterministic replay receipt

From the repository root, build the native replay executable and run it on a
local single-session ITCH gzip archive.

```sh
cmake --preset dev
cmake --build --preset dev --target replay_rows
python3 -B python/analysis/replay_receipt.py build/dev/replay_rows session.gz \
  --cost-ns 300 --workers 2 > replay.tsv
ctest --preset dev -R simulation.deterministic_receipt
```

Use a fresh output path for each run. Quote scoring requires both Start and
End of Market Hours (`S/Q` and `S/M`) inside the session. A valid complete
session can have zero eligible quotes. The receipt describes one full session
with a supplied constant service cost and diagnostic worker assignment
`stock_locate % workers`. Exchange timestamps provide the modeled arrival
clock. Ties follow source ordinals. Every displayed update advances its
worker, including work before the first eligible quote. The service input is
an explicit assumption. The isolated timings retain the same arrivals and
service costs with one FIFO clock per locate.

Version 5 uses ASCII records with tab-separated fields and LF line endings.
Numeric fields are decimal unless they are digests. The archive digest hashes
the compressed bytes sent to the native replay. The final receipt digest
hashes every byte before its own line, including the preceding newline.
Archive paths, wall-clock times, and local machine metadata are omitted from
the deterministic bytes. Record run provenance and environment separately
when collecting experimental evidence.

| Row | Fields after the row name |
|---|---|
| `ticktangle_replay_receipt` | Schema version |
| `archive_sha256` | Input SHA-256 |
| `config` | Cost in ns, workers, owner rule, effective clock, tie policy, replay scope |
| `totals` | Input messages, registered instruments, jobs, eligible versions, expired versions, censored versions, intrinsic misses, isolation-recoverable misses |
| `message` | Type, input count |
| `owner` | Locate, worker, exact padded stock |
| `exclusion` | Locate, reason, count of masked observations or boundary events |
| `version` | Locate, barrier ordinal and time, bid and ask ticks, successor ordinal and time, censor reason. A dash represents an absent field |
| `job` | Ordinal, locate, type, worker, arrival, shared start and finish, isolated start and finish |
| `score` | Locate, barrier ordinal, successor ordinal, lifetime, shared finish, expired as 0 or 1, isolated finish, shared minus isolated finish, outcome |
| `busy` | Barrier ordinal, worker, busy-period start, barrier arrival, shared start, shared finish, target-only finish |
| `ahead` | Barrier ordinal, preceding job ordinal, stock locate, shared start and finish, role at arrival, service remaining at arrival |
| `remove` | Barrier ordinal, rival locate, completion without that rival, advance from shared finish, rescued as 0 or 1 |
| `receipt_sha256` | SHA-256 of all preceding receipt bytes |

Message counts sort by type byte. Owners, exclusions, and versions group by
locate. Within each locate, exclusions follow schema order and versions follow
barrier order. Jobs follow source order. Scores follow locate and barrier order.
The runner buffers native output in a temporary file and publishes the receipt
after successful archive validation, queue replay, and scoring. Archive record
errors report a one-based source ordinal, a zero-based byte offset in the
inflated stream at the frame length prefix, and the type when available.
Gzip errors report the position reached in the compressed stream.

A finish at the successor arrival is expired. An expired version is intrinsic
when it also expires on its isolated clock. It is isolation-recoverable when
its isolated finish precedes the same deadline. The two counts sum to total
expirations. Versions without a successor remain censored.

For the first eight eligible misses of each class in score order, the receipt
traces every preceding job on the same worker back to the last idle boundary.
A worker is treated as drained when its previous completion equals the next
arrival. At the barrier arrival an earlier job is one of the following.

- `completed_before_arrival` has zero residual service and may explain inherited delay.
- `in_service` straddles the arrival, with only its unfinished duration remaining.
- `queued_ahead` starts at or after the arrival and contributes its full service.

Residual service sums to the barrier's shared queue wait. Removing the group
of rival jobs from the busy period reproduces the full isolated finish. Each
`remove` row drops only the named rival's jobs and preserves the original
arrivals, service costs, and order of retained jobs. Rows sort by rival locate
within a witness. A rescue requires a shared miss and a finish strictly before
the deadline after removal. Report each rival's effects individually. Several
rivals can independently rescue the same quote, and some quotes can require
multiple removals before any rescue is possible.

## Full-session resource use

`replay_rows` reads the compressed archive once. Shared and isolated FIFO
clocks advance as jobs arrive. The engine saves job timings and finalized
quote history in private temporary files, with a fixed-size block buffer per
instrument. It reads the history back in receipt order after archive
validation. Busy-period witnesses scan the saved worker prefix with one clock
per rival, so even a long busy period does not require a job-sized memory
buffer.

Set `TMPDIR` to a private directory on a disk with sufficient free space.
Scratch files are unlinked as soon as they are opened and cleaned up when
their handles close. Budget disk space for the binary history, the receipt
runner's staged TSV, and the destination receipt. RAM still depends on live
orders, instrument count, and worker count. Disk use grows with job and
quote row counts.

A Release comparison against the previous replay executable on macOS arm64
produced identical native TSV bytes for all three synthetic workloads. Peak
resident memory fell from about 140 MiB to 5 MiB for one million depth jobs,
from 556 MiB to 5 MiB for four million depth jobs, and from 345 MiB to 5 MiB
for one million jobs with frequent quote changes. A separate fixture with
three interleaved instruments and a busy prefix over 1,000 jobs checks the
pre-change output digest in CTest. Full market sessions still need a resource
check using their actual live books and output sizes.
