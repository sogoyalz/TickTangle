# 04 · Data you can actually start with

**First:** after checking terms, AAPL depth 10 below. Then the other four ZIPs. **First raw feed:** Dec 8, 2025, then Dec 9. Avoid buying data. Dates are US Eastern session dates; decimal GB. [Provider references M5–M9](docs/design/REFERENCES.md). Availability is a point check, not a promise or a license. No whole archive was fetched, verified end-to-end or analyzed for this guide.

## A · Small mechanics exercise, not the market

LOBSTER, June 21, 2012, same 09:30–16:00 window indicated by member names. [Provider page](https://php.lobsterdata.com/info/DataSamples.php) also offers depths 1 and 5. All five depth-10 links responded HTTP 200 to HEAD; bounded ZIP directory reads gave the two CSV sizes below, plus a 4,790-byte readme each.

|Direct ZIP|ZIP bytes|Book bytes|Message bytes|
|---|---:|---:|---:|
|[AAPL](https://php.lobsterdata.com/info/sample/LOBSTER_SampleFile_AAPL_2012-06-21_10.zip)|7,318,779|93,481,244|16,641,275|
|[AMZN](https://php.lobsterdata.com/info/sample/LOBSTER_SampleFile_AMZN_2012-06-21_10.zip)|4,814,504|63,216,242|11,248,750|
|[GOOG](https://php.lobsterdata.com/info/sample/LOBSTER_SampleFile_GOOG_2012-06-21_10.zip)|2,812,466|34,073,243|6,094,817|
|[INTC](https://php.lobsterdata.com/info/sample/LOBSTER_SampleFile_INTC_2012-06-21_10.zip)|8,266,754|158,466,105|25,663,091|
|[MSFT](https://php.lobsterdata.com/info/sample/LOBSTER_SampleFile_MSFT_2012-06-21_10.zip)|8,956,947|170,192,771|27,582,358|

Easy CSV. Read only time, event type and first four book fields initially. Parse decimal seconds after midnight as digits padded to ns, never floating epoch times; effective precision depends on file. Integer prices in ten-thousandths. Message types cover submission, partial cancellation, deletion, visible/hidden execution, cross and halt codes per edition; check actual observed set. Respect placeholders for absent levels and halt encodings. Keep row alignment. These are **selected events with supplied snapshots**, not an initial full-depth state or a complete traffic record. Cross-symbol tie order is absent. Five symbols, one date, old market, ~0.61 GB expanded. This tests definitions and parsers only. Check included readme and provider terms before use or publication; no assumption of redistribution rights.

## B · Primary multi-instrument trace

[Nasdaq index](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/). The eight links below were listed and returned HTTP 200 with these Content-Length values. A bounded 4 KiB Dec 9 prefix inflated to a big-endian length 12, type S, then length 39, type R. This checks framing, **not** the whole day's integrity. Sidecar names ending `.txt.done` were listed; contents not verified, do not assume SHA-256. A 3–6× expansion is a planning allowance, not a measured compression ratio.

|December 2025 date / direct gzip|Compressed bytes|Estimated expanded GB|Proposed role|
|---|---:|---:|---|
|[08](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S120825-v50.txt.gz)|8,775,891,119|26–53|Pilot, fit|
|[09](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S120925-v50.txt.gz)|7,929,915,419|24–48|Pilot, chronological check, later fit|
|[10](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S121025-v50.txt.gz)|11,557,662,295|35–69|Development stress: [14:00 FOMC](https://www.federalreserve.gov/newsevents/pressreleases/monetary20251210a.htm)|
|[11](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S121125-v50.txt.gz)|10,471,034,001|31–63|Tuning|
|[12](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S121225-v50.txt.gz)|12,551,644,054|38–75|Tuning / lock|
|[16](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S121625-v50.txt.gz)|11,686,489,681|35–70|Held out|
|[17](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S121725-v50.txt.gz)|12,769,140,400|38–77|Held out|
|[18](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S121825-v50.txt.gz)|11,852,421,185|36–71|Held out|

Other dated gzip entries visible at the root, listing only, not individually verified: [Jan 30 2019](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/01302019.NASDAQ_ITCH50.gz), [Mar 27 2019](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/03272019.NASDAQ_ITCH50.gz), [Jul 30 2019](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/07302019.NASDAQ_ITCH50.gz), [Aug 30 2019](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/08302019.NASDAQ_ITCH50.gz), [Oct 18 2019](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S101819-v50.txt.gz), [Oct 30 2019](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/10302019.NASDAQ_ITCH50.gz), [Dec 30 2019](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/12302019.NASDAQ_ITCH50.gz), [Jan 30 2020](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/01302020.NASDAQ_ITCH50.gz), [Jul 13 2021](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S071321-v50.txt.gz), [Aug 13 2021](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S081321-v50.txt.gz), [Nov 28 2025](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S112825-v50.txt.gz), [Jun 12 2026](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/S061226-v50.txt.gz). Range ~3.5–17.9 GB. Treat short sessions separately. Two May names omit the year; a February 2022 subdirectory timed out. A checksum-only listing is not a verified dataset. Do not guess missing dates.

Moderate difficulty: gzip stream of length-framed TotalView records, not text despite name. Venue-wide Nasdaq displayed orders, not all venues, hidden intentions or the national best price. Count unique directory entries, observed active instruments and eligibility separately per day. Timestamp is six-byte ns since midnight, not wall-clock receipt or accuracy certification. [Message coverage and reconstruction](docs/design/08_ORDER_BOOK_DESIGN.md). Good for historical cross-symbol order and conditional arrival models. Missing packet boundaries, serialization, network jitter and receiver batching can invent spacing or suppress/shift coincidences. The direction of bias is unknown.

## C · Clock audit, conditional extension

[Databento XNAS A-feed ZIP, Aug 22 2023](https://sample-pcaps-dl.databento.com/xnas/20230822/ny4-xnas-tvitch-a-20230822.zip). HEAD 200, 10,201,282,335 bytes. A 65,536-byte suffix had 103 ZIP64 central entries totaling 10,245,696,246 bytes of inner payloads, with `.pcap.zst` names including 13:30 and 20:00. A partial-file ZIP reader rejected the absolute locator; directory signatures/counts were inspected separately. This is **not** proof of a usable complete session. Budget ~30–70 GB for a raw expansion as a rough estimate only; stream Zstandard members instead. Check full ZIP64 offsets/CRC, Zstandard frames, capture magic (micro/nanosecond resolution), link type, timezone, snapshot length, sequence gaps, directory and trading-state coverage. Stop if critical initialization is absent. ZIP member timestamps are not event times.

Hard: parse packets, validate transport (MoldUDP64 if confirmed), then ITCH. Verify channel/session identity and per-record order, actual instrument count and venue before claims. Receive time belongs to the capture point, not your Mac, and all messages in one datagram share that timestamp. Do **not** infer a particular NIC, synchronization accuracy or timestamp edge from a filename. No second free comparable XNAS date confirmed here. [Historical PCAP catalog](https://databento.com/pcaps) and [normalized MBO](https://databento.com/docs/datasets/xnas-itch) are alternatives subject to availability, entitlements, terms and quote. Check dates, completeness, dataset flags, instrument mapping and price before any purchase. Normalized `ts_recv` is not proof of packet membership. No trial credit assumed.

Compare both clocks on **these same decoded messages**; never compare this day to December and call the difference network delay. Keep feed sequence, derive both schedules, report packet-only collapsed transitions and matched opportunities separately. This day is a sensitivity exercise, not a fourth future test date.

## D · Synthetic, always available

Author the [tiny fixtures](docs/design/15_TESTING_STRATEGY.md) later: invented IDs, integer ns, add/execute/delete/replace, halt and packet flags, 1–4 symbols, kilobytes, no trading date or vendor data. Easy and exact. Deterministic burst trains and independent shifted streams test causality under the model, never prevalence. Use a chosen license only for your own material.

## Acquisition contract for development, not performed here

1. Check applicable provider/exchange terms for local research, institutional transfer, derived publication and retention. Public download is not permission to republish. Ask for written clarification if uncertain. No raw or reconstructible traces in Git, public CI, slides or shared storage. No bypassing access controls.
2. Record URL, date, size, terms decision, version, free disk and maximum bytes. Download manually to private temporary storage, check status and size, stream SHA-256, compare provider checksum if understood, verify gzip/ZIP integrity to EOF, then rename locally. Personal SHA-256 detects subsequent changes, not source authenticity.
3. Read each raw day once if practical. Persist compact features and a few initialized windows, not CSV dumps. Keep a rerun manifest before retiring any local copy per terms. If disk or repeat access is uncertain, reserve space for the two pilot days first. Freeze date roles before opening outcomes. See [hardware](docs/design/13_HARDWARE_GUIDE.md).
