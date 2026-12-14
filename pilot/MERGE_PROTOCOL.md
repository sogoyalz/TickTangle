# Phase Zero five-symbol merge protocol v1

Frozen before running the five-symbol merge. Use the June 21, 2012 LOBSTER depth-10 samples for AAPL, AMZN, GOOG, INTC and MSFT. Pair each message row with the order-book row at the same one-based source row number. Reject unequal row counts, unexpected layout and within-symbol timestamp inversions. Convert decimal seconds after midnight to integer nanoseconds without rounding. Retain all accepted rows in the merge.

## Order and tie sensitivity

- Primary order sorts by timestamp, then ticker in ascending lexical order, then source row in ascending order.
- Sensitivity order sorts by timestamp, then ticker in descending lexical order, then source row in ascending order. Reverse only the ticker priority inside a tie. Timestamps and every within-symbol sequence stay in their original order.
- An exact timestamp shared by at least two tickers is a cross-symbol tie. Report its count and the share of all rows falling inside such groups. Count every row in a qualifying group, including repeated rows for one symbol.
- Both policies are synthetic. The separate samples do not establish the exchange-wide arrival order. Require the two runs to agree on the row inventory, tie counts and per-symbol version summaries.

## Price snapshots and lifetimes

The price pair is the best displayed bid and ask without sizes. Use the same regular-hours and book masks as the [single-pair reader](README.md#receipt-command). Status rows, crosses and invalid snapshots terminate an episode even if the prices repeat. The first valid pair in a new episode establishes a baseline. Within the episode, collapse same-time rows to the last valid pair. A net change creates a version. Its lifetime ends at the next distinct valid price change in the same episode. Censor a version at a boundary or end of input if it has no successor. Report counts and lifetime bounds using integer nanoseconds. Preserve masks and reconcile eligible plus censored versions with the number created.

Use the downloaded samples for private format and ordering validation. Keep archives and row-level data outside the checkout. Queue scoring and any inference about the wider market are outside this run.

## v2 diagnostic for unexpected precision

The v1 run stopped before producing an aggregate receipt. The AMZN, INTC and MSFT files contain 10 timestamps with 12 fractional digits and nonzero sub-nanosecond tails. Keep strict nanoseconds as the default. For a separate merge diagnostic, represent the written decimal values exactly on an integer picosecond grid and reject more than 12 fractional digits. Apply the original tie, source-order and episode rules unchanged. Recorded precision does not establish exchange clock accuracy. Report version lifetimes in the selected grid and keep this result separate from the v1 failure.

## CSV queue check

For the first scoring run, use the five validated CSV pairs, v2 timestamps, and ascending ticker tie priority. Charge one hypothetical 300 ns job for every accepted row, including depth-only and masked rows. This costs 300,000 ticks on the selected grid. Start all queues idle at the beginning of the input. The primary run assigns all five symbols to one FIFO worker. The dedicated-worker control assigns each symbol its own worker with the same arrivals and costs.

Use the completion of the last valid row in a changed price group as its barrier. Score that completion when the next distinct price change in the same episode supplies a deadline. Price masks and censorship affect the denominator only. Workers still process the matched rows in order. Finishing exactly at the deadline counts as expired. Require identical order digests and version denominators in both runs. Verify that expired equals intrinsic plus isolation-recoverable, and that the dedicated-worker run has zero isolation-recoverable misses and the same intrinsic count.

This is an integration check on selected sample rows under assumed service times. The service cost, workload and arrival schedule do not represent calibrated receiver measurements or full-market traffic.
