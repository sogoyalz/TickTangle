# Phase Zero checkpoint

The pilot starts with [hand calculations](ORACLE.md) and one paired-CSV receipt. The receipt verifies row counts, ordering, exact integer nanoseconds, event counts and top-of-book masks. It does not establish quote lifetimes, exchange-wide workload or recoverable misses.

## Access ledger

| Input or resource | Evidence and current decision |
|---|---|
| LOBSTER AAPL, June 21, 2012, depth 10 | The [sample page](https://php.lobsterdata.com/info/DataSamples.php) offers the archive and the [demo](https://php.lobsterdata.com/info/help_codeHelp.php) explicitly loads sample data to explain the file format. The bundled September 2013 readme documents the CSV pair and contains no additional use terms. This supports a private format check. The [terms page](https://php.lobsterdata.com/termsAndConditions.php) directs subscription users to their contracts. Broader research use, third-party transfers and publication rights remain unconfirmed. |
| Nasdaq historical feed | The [archive index](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/) lists the planned files. The [raw-feed access check](#nasdaq-raw-feed-preflight) records the agreement search and the headers-only probe. The archive-specific permission remains unconfirmed. |
| Local storage | `df -Pk TickTangle` reported about 528 million available KiB at this checkpoint. Check the available space again before acquisition. Store authorized inputs outside the Git checkout. |
| Texas Tech compute | The [account page](https://www.depts.ttu.edu/hpcc/accounts/index.php) describes faculty sponsorship. Sponsorship, allocation and transfer permission remain pending. Local synthetic checks require none of these. |

Use the [provider format](https://php.lobsterdata.com/info/DataStructure.php) for pause, quoting-only and trading-resumption codes. Public artifacts should contain authored fixtures or explicitly permitted aggregates only. The [data acquisition rules](#data-acquisition-rules) control later intake.

## Receipt command

Use Python 3.11 or later with an already available CSV pair outside the checkout. Keep both files unchanged while running the command.

```sh
python3 -B pilot/inspect_sample.py /path/to/message.csv /path/to/orderbook.csv --depth 10
```

The command streams matched rows and reports JSON on success. It assumes trading is active until a halt indicator appears. Both halt and quoting-only status exclude subsequent rows until explicit trading resumption. A status row is always masked, even when its book snapshot repeats the preceding one. Equal timestamps preserve input order. This first reader inspects top-of-book fields only. Matching row counts cannot establish that two files came from the same source, so check the archive inventory and provider readme before accepting a real receipt.

The first synthetic CLI check accepted one ten-row pair and rejected eight malformed variants. Checks covered exact nanoseconds, a timestamp tie, status masks, counts and both input digests. Rejections covered unmatched rows in either direction, a timestamp inversion, excess fractional precision, unsupported event and status codes, a wrong column count and a negative size.

## AAPL receipt

Source: [provider's AAPL depth-10 sample](https://php.lobsterdata.com/info/sample/LOBSTER_SampleFile_AAPL_2012-06-21_10.zip). The 7,318,779-byte archive passed ZIP integrity checks. The exact two named CSV members were inspected outside the checkout. The archive digest is a local provenance record.

| Check | Result |
|---|---|
| Message and book rows | 400,391 each, independently counted and matched by the reader |
| Shape | Six message fields and 40 book fields in every pair |
| Timestamp range | 34,200,004,241,176 to 57,599,913,117,637 ns after midnight |
| Ordering | 16,062 equal-timestamp adjacencies and no inversions |
| Snapshot masks | All 400,391 rows passed the reader's top-of-book mask |

| File | SHA-256 |
|---|---|
| Archive | `326839316d67d7819ca0541ffdf73cdb044d6ae4105cce0ef9c615e8848e9d43` |
| Message CSV | `6562394b996138d5c4527b1282e77a1a385e844110550c34628fbd73bc5411e5` |
| Order-book CSV | `ed75450031996e81bdc5fc985f6afe6851c81d7b2b39bccf13c56d845fe6ff5d` |

The archive contained event types 1–5. Halt, resumption and cross-trade masking remain covered by synthetic inputs only. The receipt validates the parser and top-of-book masks for this sample. Deeper level values, quote lifetimes and market-wide interference are outside this check.

## Five-symbol receipt

The [merge protocol](MERGE_PROTOCOL.md) specifies the frozen ticker tie orders and the later precision diagnostic. All five public depth-10 ZIPs passed their integrity checks and carried byte-identical readmes. CSV members were matched by ticker, date, session and depth. Row counts were checked independently of the merge. The archives and per-row data stayed outside the checkout.

The strict v1 command rejected the first timestamp with more than nine fractional digits before emitting a receipt. An independent decimal scan found 10 nonzero sub-nanosecond values across AMZN, INTC and MSFT. No rows were dropped or rounded for the v2 run. To reproduce v2 from a directory containing the ten extracted CSVs:

```sh
python3 -B pilot/merge_samples.py /path/to/private/sample-directory --picosecond-literals
```

| Ticker | Paired rows | Versions with successor | Censored versions |
|---|---:|---:|---:|
| AAPL | 400,391 | 62,677 | 1 |
| AMZN | 269,748 | 26,600 | 1 |
| GOOG | 147,916 | 22,993 | 1 |
| INTC | 624,040 | 3,189 | 1 |
| MSFT | 668,765 | 4,011 | 1 |
| Total | 2,110,860 | 119,470 | 5 |

Both v2 passes produced 1,954,689 exact timestamp groups and zero cross-symbol groups. The independent decimal tally agreed. Both passes produced order SHA-256 `02eeb6a37b4efb6cfd7e96a1ba534a91a2c07a53f2e86cf906641761b58cadf0` and identical per-symbol counters and lifetime summaries. The digest covers ordered timestamp ticks, ticker and source row. It does not fingerprint snapshot contents. The fixture with deliberate cross-symbol ties produced different order hashes and identical per-symbol summaries, and also exercised same-time reversion, episode boundaries and censoring.

## Queue scorer hand check

The scorer advances a shared clock per worker and an isolated clock per symbol. Both use identical arrival and service values. The caller supplies a fixed worker map and jobs in arrival order using one consistent integer time unit. For a scored version, pass the completion of its barrier job and the next distinct valid price arrival from the same episode. A missing successor is censored. Deadline equality is a miss.

```sh
python3 -B -m unittest discover -s pilot -p test_queue_scoring.py -v
```

The F1–F8 hand fixtures match every target start, shared finish, isolated finish and expiration flag. Dedicated workers reproduce isolated finishes with zero isolation-recoverable misses. The tests also cover rival-removal alternatives, tie order, zero service, censoring and invalid input.

## Five-symbol queue receipt

The [CSV queue protocol](MERGE_PROTOCOL.md#csv-queue-check) fixes one hypothetical cost of 300 ns per matched row. The command runs the same input once on one shared FIFO worker and once with dedicated workers:

```sh
python3 -B -m unittest discover -s pilot -v
python3 -B pilot/merge_samples.py /path/to/private/sample-directory --picosecond-literals --score-service-ns 300
```

All eight tests passed. The added integration fixtures check that the last row in a timestamp group provides the barrier, masked rows still consume service, and an unchanged-price halt censors the open version.

| Ticker | Versions scored | Shared expired | Intrinsic | Isolation-recoverable |
|---|---:|---:|---:|---:|
| AAPL | 62,677 | 3 | 3 | 0 |
| AMZN | 26,600 | 0 | 0 | 0 |
| GOOG | 22,993 | 0 | 0 | 0 |
| INTC | 3,189 | 0 | 0 | 0 |
| MSFT | 4,011 | 0 | 0 | 0 |
| Total | 119,470 | 3 | 3 | 0 |

Both configurations processed 2,110,860 rows, censored five versions, and reproduced the unscored receipt's order digest, masks and lifetime summaries. All three AAPL expirations remained in the dedicated-worker control. This result applies to the selected sample rows and the stated service assumption. Zero isolation-recoverable misses does not establish zero queueing delay or zero interference in a full feed.

## Nasdaq raw-feed preflight

Checked December 14, 2026. Nasdaq's [archive listing](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/) and its parent directory show available files without archive-specific terms. The [legacy agreements link](https://www.nasdaqtrader.com/Trader.aspx?id=AgreementsData) and the [redirected agreement portal](https://data.nasdaq.com/agreements_forms_policies_usage_reporting) returned 404. The [current TotalView product URL](https://data.nasdaq.com/databases/NTV) responded but did not expose an archive-specific grant in the fetched page. The [ITCH 5.0 specification](https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/NQTVITCHspecification.pdf) was reachable. It is the format reference. These checks did not establish whether local offline research, retention or release of aggregate results is permitted for the December 2025 archive. Seek written confirmation for the intended use under the [data acquisition rules](#data-acquisition-rules).

The [archived November 2024 Nasdaq product page](https://web.archive.org/web/20241126174818/https://www.nasdaqtrader.com/Trader.aspx?id=ITCH) describes subscription access to daily files through a secured site or SFTP and lists agreements for starting a feed. The [Nasdaq access guide](https://www.nasdaqtrader.com/content/technicalSupport/specifications/dataproducts/ITCHFTP.pdf) confirms that the SFTP path requires a Historical TotalView-ITCH account. These sources cover the subscriber service. Neither establishes the usage terms of the separately accessible `emi.nasdaq.com` directory or an evaluation exception for the Dec 8 file. The 4 KiB GET stays pending. Ask Nasdaq which terms cover bytes 0–4095 of the exact listed URL for a private parser check. Confirm full-file offline research, retention and publication of aggregate results separately.

| Probe | Verified result |
|---|---|
| Ordinary HEAD on [Dec 8 gzip](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S120825-v50.txt.gz) | HTTP 200, content length 8,775,891,119 bytes, advertised byte ranges |
| HEAD requesting bytes 0–4095 | HTTP 416 with `Content-Range: bytes */0`. This leaves GET range behavior unverified. |
| Listed Dec 8 `.done` sidecar | Returned 404. No provider digest was verified. |
| New real-feed body received | None. The prior Dec 9 sketch remains a historical check. |

The local prefix reader accepts at most 256 KiB of compressed input and caps inflation at 4 MiB. It checks the session-start record, lengths for all 22 layouts supported by the native decoder, and timestamp bounds. Its receipt distinguishes a range cut from a complete gzip member. An unfinished member cannot provide a whole-file integrity result. An unsupported frame fails the check. The reader does not reconstruct books, infer throughput from the startup prefix, or establish job counts for the session.

```sh
python3 -B pilot/inspect_itch_prefix.py /path/to/authorized/prefix.gz
python3 -B -m unittest discover -s pilot -v
```

All 14 tests passed, including six new synthetic checks covering the archive header, timestamp inversions, an intentional range cut in a header or body, invalid frames, byte caps and checksum failure. Once the use terms are confirmed, request only the first 4 KiB. Verify that the GET returns HTTP 206 with a matching range and byte count. Abort any response that ignores the limit. Keep the prefix outside the checkout and expand the byte budget only after the first check reconciles.

### Verifying an authorized local range

This command reads a saved body and a small JSON record. It never makes a request. Check the [data acquisition rules](#data-acquisition-rules) first. Verify December 8 before proceeding to December 9. Stop the transfer at the approved byte limit, even if the sender ignores the range. Never store credentials in a record.

Use a private UTF-8 JSON object of at most 16 KiB. Keep its SHA-256 independently as RECORD_PIN. The first request is for exactly 4096 compressed bytes. These are the complete fields.

|Fields|Required values|
|---|---|
|schema, scope|Integer 1 and either synthetic or nasdaq_v1. Standalone exports allow only synthetic.|
|day, file|2025-12-08 and S120825-v50.txt.gz, or 2025-12-09 and S120925-v50.txt.gz|
|provider, source_id, authorization|Nonempty references to provider, date-specific source and rights record|
|status, content_length|Integer HTTP status 206 and the exact integer body length|
|content_range|The observed header value in the form `bytes 0-4095/TOTAL`, with TOTAL replaced by the decimal length of the full object|
|sha256|Lowercase SHA-256 of the saved compressed bytes|

```sh
umask 077
python3 -B pilot/inspect_itch_prefix.py "$BODY" --range-record "$RECORD" \
    --record-pin "$RECORD_PIN" --day 2025-12-08
```

Preserve stdout and stderr and the exit code in a fresh private location. Check provider identity, total length and the permitted maximum independently. Keep `first_sha256` from the initial successful check. For a separately authorized expansion use a fresh body, record and pin for the same date, plus `--requested-bytes "$TOTAL_REQUESTED" --first-sha256 "$FIRST_PIN"`. The larger response must start at zero and reproduce the initial 4096 bytes exactly. The limit is 256 KiB compressed and 4 MiB inflated. The program checks framing and header fields available before the cut. It reports complete-frame and inflated-prefix hashes separately. The local read and inspection durations exclude network time and do not predict replay throughput. This is a partial-file check. Neither the provider nor the full archive can be authenticated by these local hashes.

## Task status

| Task | State | Evidence and next action |
|---|---|---|
| P0-T01 | Oracle recorded | [Displayed-book walkthrough and F1–F8](ORACLE.md). |
| P0-T02 | Sample format check cleared | Public sample and demo reviewed. Broader data rights and campus access remain pending. |
| P0-T03 | AAPL receipt verified | Real CSV pair, bundled readme and digests checked. |
| P0-T04 | v2 diagnostic verified | Strict v1 rejected excess precision. The two lossless decimal-order passes completed and reconciled. |
| P0-T05 | Hand and CSV checks verified | F1–F8 match. The five-symbol scoring run reconciled against the dedicated control and the unscored receipt. |
| P0-T06 | Preflight verified, live prefix pending | Bounded reader tested with authored frames. Archive-use confirmation and a supported GET range remain open. |
| P0-T07–T08 | Pending | Full-market comparisons and pilot decision require authorized inputs and more evidence. |

## Phase Zero decision and first native checkpoint

**Narrow to a fixture-backed engineering build.** Paid access is out of scope.
The real AAPL format check and five-symbol CSV runs exercise the ingestion and
scoring pipeline. At the single assumed cost of 300 ns per row, the five-symbol
run produced three intrinsic misses and zero isolation-recoverable misses.
Raw-feed inventory, calibrated costs, the two-date placement comparison, and
real-feed witness checks are unavailable. The empirical placement gate remains
unmet. Synthetic fixtures can establish decoder behavior under controlled inputs.

P1-T01 and P1-T02 can be reproduced from the project root with CMake 3.21 or
later, Ninja, and a C++20 compiler.

```sh
cmake --preset dev
cmake --build --preset dev
ctest --preset dev
python3 -B -m unittest discover -s pilot -q
```

The native test checks every two-buffer split of a two-frame stream, every
nonempty truncated prefix of one frame, and four out-of-range lengths.
The framer handles uncompressed length-prefixed bytes. Typed message validation
and compressed stream integrity are subsequent decoder checkpoints.

### P1-T03 · Typed common header

The native decoder reads the raw message type, unsigned stock locate and
tracking number, and six-byte big-endian timestamp in nanoseconds since midnight.
The timestamp check matches the pilot prefix reader's range. Message type and
body validation are delegated to message-specific decoders.

The hand-encoded fixture uses locate bytes `23 45`, tracking bytes `67 89`,
and timestamp bytes `12 34 56 78 9a bc`. The decoder returns 9,029, 26,505,
and 20,015,998,343,868 ns both directly and through the one-byte-at-a-time
framer. It also checks all incomplete header lengths and the day boundaries.
Both native tests passed on Apple Clang 21 in the dev preset and a fresh
AddressSanitizer and UndefinedBehaviorSanitizer build. All 14 pilot tests passed.

### P1-T04 · Session registry

The native registry consumes framed ITCH 5.0 Stock Directory (R), Stock
Trading Action (H), and System Event (S) bodies. It preserves eight-byte
stock names, assigns zero-based keys in directory arrival order, and
initializes trading state as unknown until an H record arrives.

An O event opens a session. Intermediate events advance the session phase
in wire order. The registry allows skipped intermediate phases and checks
ordering. Archive completeness is a separate validation step. A C event
closes the session and discards both mapping indexes. Records for the new
session establish their own mappings and trading states.

Hand-encoded fixtures exercise framed registration, all four trading states,
the six system events, malformed records, duplicate mappings, and an
overnight locate reuse. The registry interprets the fields relevant to
mapping and state. Other directory fields and the trading-action reason
remain outside its scope.

### P1-T06 · Message classification and gzip integrity

The native build now requires platform zlib. The decoder shares one ITCH 5.0
type and length table across archive validation, session control, and order
delta decoding. Administrative records, trade reports, and imbalance records
have distinct classifications from displayed order deltas.

The adapter streams one gzip member through fixed-size buffers and checks
CRC32, the uncompressed size in the trailer, complete ITCH framing, and
message lengths. It rejects trailing bytes and concatenated members. Sink
callbacks receive provisional records in source order. Callers must wait for
successful completion before publishing results or scoring. Session sequence
and inventory reconciliation belong to the next checkpoint.

The synthetic archive test exercises 4,600 classified records across buffer
boundaries, every truncated prefix of a small gzip member, bad CRC32 and
size fields, unknown message types, and incomplete or wrong-length frames.
No external feed is needed.

### P1-T07 · Session inventory and synthetic checks

The native inventory returns per-type counts, a total, and counts of
registered instruments and displayed deltas after validating one gzip
archive. The first and last frames must be Start and End of Messages.
Intermediate phases may be skipped and must advance in order when present.
Order deltas require a registered locate, and adds must agree with its
directory symbol. The receipt checks archive structure and counts. Live
order consistency and independent feed reconciliation remain future work.

The synthetic session fixture reconciles six frames, including one
directory entry and one add, and exercises malformed session boundaries,
invalid mappings, and a corrupt gzip trailer.

The synthetic workflow runs the native and pilot tests under GCC and Clang
on Linux. The Clang job adds ASan, UBSan, and a 5,000-run libFuzzer smoke
test over generated raw and gzip seeds. To reproduce with Clang and
libFuzzer available locally:

```sh
cmake -S . -B build/fuzz -G Ninja -DCMAKE_CXX_COMPILER=clang++ -DTICKTANGLE_FUZZ=ON
cmake --build build/fuzz
ctest --test-dir build/fuzz --output-on-failure
```

On macOS, use a Clang installation that ships libFuzzer and supply
`-DCMAKE_OSX_SYSROOT="$(xcrun --show-sdk-path)"` if the SDK is not detected.

## Rehearse decimal precision without original samples

From the project root, use a new private directory for each invocation.

```sh
umask 077
mkdir -p results
python3 -B pilot/decimal_rehearsal.py results/decimal-example
```

Each generated calendar includes five depth-ten pairs. The same symbol can change and revert at one instant. A later tied row supplies the barrier. A cross censors a version, then a trading state change and a new baseline precede the next episode. The test compares both ticker orders to an independent sort on exact rational seconds. The independent completion of row i is the maximum over prefix starting positions j of arrival[j] plus (i − j + 1) service costs. Applying that expression to just the matching symbol gives the own-symbol clock.

The strict nanosecond reader must reject the finer fixture without returning a receipt. The diagnostic retains picosecond literals exactly. The two runs share no rounded timestamps. The scoring comparison uses the original ascending ticker priority with the same assumed 300 ns per accepted row.

The single-pair reader hashes the ASCII lines it consumes, including original line endings, and verifies those bytes against the files after inspection. The five-symbol receipts now include an additional `source_sha256` map of the ten inputs. Each pair of passes must agree on those bytes even if a price edit preserves all order and lifetime summaries. Keep the sources unchanged until completion. Hashes establish local consistency only. These generated examples cannot reproduce the original CSV evidence or retroactively satisfy strict v1.

## Data acquisition rules

1. Check the provider and exchange terms for local research, transfer, derived publication and retention. A public download is not permission to republish. Ask for written clarification if uncertain. Keep raw or reconstructible traces out of Git, public CI and shared storage, and do not bypass access controls.
2. Record the URL, date, size, terms decision, version, free disk space and maximum bytes. Download manually to private temporary storage. Check the status and size, compute SHA-256, compare the provider checksum if there is one, verify the gzip or ZIP to its end, then rename the file. Your own SHA-256 detects later changes. It does not prove the source is authentic.
3. Read each raw day once if practical. Keep compact features and a few initialized windows instead of CSV dumps. Keep a manifest for reruns before deleting any local copy. Fix the role of each date before looking at outcomes.
