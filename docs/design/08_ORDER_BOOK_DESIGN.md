# 08 · Reconstruct displayed state, not a matching engine

The feed tells you what changed. You are not deciding which incoming order should trade. To recover the next best price after a deletion you need all resting **displayed** orders, including deep ones. You need order-level identity and per-price totals, not queue priority, individual fill simulation or a linked list at each level. [M5](REFERENCES.md) is normative; freeze the applicable spec for the trading date.

## Binary contract

For the verified archive framing read an unsigned big-endian two-byte **body length**, then exactly that many bytes, including type. A zero length is the optional [BinaryFILE](https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/binaryfile.pdf) end marker, and nothing may follow it. Reject oversize, short reads and mismatches. At zero-based body offsets: type 0, locate 1–2, tracking 3–4, timestamp 5–10. Read the six timestamp bytes explicitly into a wider integer. Do not cast a packed buffer to a C++ struct. Record offset, type and source ordinal on error. EOF mid-length is not clean EOF. MoldUDP64 packets have their own header and block count, not the archive envelope around a whole packet.

|Body / bytes in 5.0|State transition|Traps|
|---|---|---|
|S / 12; R / 39; H / 25|Session boundaries; map daily locate to stock; set trading status|Validate edition. O starts messages, Q starts market hours and M ends market hours **as S event codes**, not standalone message types. H state T is trading. Halt is not an instruction to erase all resting orders.|
|A / 36; F / 40|Insert unique 8-byte order reference, side B/S, shares, stock and limit price. F adds attribution.|Check stock against directory. No double-add.|
|E / 31; C / 36|Subtract executed shares from referenced order and its original level; remove at zero.|C can give a different execution price and printability. Do not deduct at the trade price. Do not skip nonprintable executions.|
|X / 23|Subtract canceled **amount**.|Not the new remaining amount. Reject overdraft.|
|D / 19|Remove entire remaining quantity.|No quantity field; deletion of unknown reference is evidence of trouble.|
|U / 35|Validate old ID and fresh new ID, then remove old remainder and insert new shares at new price, preserving side/stock.|One logical transition; no artificial quote between removal and insertion.|
|P / 44; Q / 40; B / 19|Non-displayed trade, cross print, broken trade: do not debit the displayed book merely because of the print.|No synthetic undo on B. Mark cross boundaries and examine affected phases. Compare spec edition for other trade types.|

Maintain an edition-specific table for all other administrative, imbalance and status messages. Count known nonmutators even if not timed. Unknown type: fail validation, consult revision, explicitly classify and add a fixture before proceeding. Session reset clears IDs and registry only at verified boundaries. Pre-market history is required; do not initialize empty at 09:30. Price comparisons use integers, not dollar strings.

## A simple reference design

`orders[id] → (side, price, remaining)` per instrument; bids and asks are ordered maps `price → aggregate shares`. Best bid = highest bid, ask = lowest ask. Use a wide checked aggregate. Reserve ID buckets if justified. For C++ select `std::unordered_map` and `std::map`; Python oracle scans all live orders from scratch on small fixtures. Avoid shared allocators with mutable state unless thread-safe. If maintaining session-global uniqueness, verify it offline before routing.

|Choice|Costs for live orders O and levels L|Trade-off / decision|
|---|---|---|
|Hash for IDs|Expected constant find, worst linear, O(O) space|Fast reference lookup; rehash spikes. Never rely on iteration order.|
|Balanced price trees|O(log L) update, O(1) endpoints, O(L) nodes|Predictable, pointer-heavy, fine first.|
|Sorted flat sequence|O(log L) lookup, O(L) insert/delete|Locality may beat tree for sparse small L; benchmark later.|
|Dense ticks + bitmap|O(1) indexed update, scanning to next price may be linear in range|Memory per symbol scales with tick range, dangerous sparse prices.|
|Intrusive FIFO by level|O(1) unlink with stable handle, added pointers per order|Only if studying queue priority, out of scope.|
|Pools or flat hash|Amortized fast reuse; explicit lifetime, limits, alignment|Only after allocator profile and identical oracle results.|

**Example:** add id 7 bid 100 × 50, id 8 bid 100 × 30, id 9 ask 102 × 20. Execute 10 of 7, cancel 5 of 8: bid 100 × 65. Replace 7 by 10 at 99 × 40, leaving 100 × 25. Delete 8: best 99 × 40. Execute the remaining 20 of 9: ask absent, terminate eligibility. The original 7 is invalid after replacement.

## Correctness before timing

No duplicate live ID, negative quantity, overflow, zero level, unknown reduction, cross-symbol reference or changed side on replace. Sum of all remaining orders at each side/price equals that level. Bid and ask are extrema, not last touched. Locked or crossed states are flagged and censored for scoring, not forcibly repaired. Verify after each mutation on small cases; on full days reconcile adds, removals, active IDs and quantities, plus scheduled full recomputations.

Compare an independent Python scan, hand bytes and C++ after every small-trace mutation, then compare sampled real initialized prefixes with a separately verified decoder or same-date vendor BBO if available. A different date or LOBSTER sample is **not** a truth oracle for December. Record whether external validation was obtained. Check sorted canonical tuples `(symbol,id,side,price,quantity)` and levels, plus the ordered per-symbol transition stream. End-state equality alone can conceal temporary errors.
