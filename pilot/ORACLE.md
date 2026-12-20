# Phase Zero hand oracle

## Displayed book

Prices and quantities come from the invented example in [the learning guide](../docs/design/01_LEARNING_GUIDE.md#lesson-1--market-as-a-changing-list). Each row is the state after the listed mutation. Prices are in dollars.

| Mutation | Bid levels, best first | Ask levels, best first | Best price pair changed? |
|---|---|---|---|
| Starting state | 100.00 × 100, 99.99 × 90 | 100.02 × 20, 100.03 × 60 | Baseline |
| Execute 15 shares of order 81 | 100.00 × 100, 99.99 × 90 | 100.02 × 5, 100.03 × 60 | No |
| Delete order 81 | 100.00 × 100, 99.99 × 90 | 100.03 × 60 | Yes |
| Cancel 10 shares of order 71 | 100.00 × 90, 99.99 × 90 | 100.03 × 60 | No |
| Replace order 71 with order 73 | 100.00 × 60, 99.99 × 90, 99.98 × 30 | 100.03 × 60 | No |
| Delete order 72 | 99.99 × 90, 99.98 × 30 | 100.03 × 60 | Yes |

## FIFO and deadlines

The following hand calculations use the invented F1–F8 jobs from [the test specification](../docs/design/15_TESTING_STRATEGY.md). All times in this table are microseconds. Shared service begins at the later of arrival and the previous worker finish. Isolated service uses the previous same-symbol finish. Completion at the deadline counts as expiration.

| Fixture | Shared work intervals in feed order | Shared start | Shared finish | Isolated finish | Deadline | E | I | P |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| F1 | A 1–2 | 1 | 2 | 2 | 6 | 0 | 0 | 0 |
| F2 | B 0–8, A 8–9 | 8 | 9 | 2 | 6 | 1 | 0 | 1 |
| F3 | B 0–3, C 3–6, A 6–7 | 6 | 7 | 2 | 5 | 1 | 0 | 1 |
| F4 | a 0–8, A 8–9 | 8 | 9 | 9 | 6 | 1 | 1 | 0 |
| F5 | B 0–4, A 4–5 | 4 | 5 | 1 | 5 | 1 | 0 | 1 |
| F6 | B 0–3, A 4–5 | 4 | 5 | 5 | 6 | 0 | 0 | 0 |
| F7 | B 0–4, a 4–6, A 6–7 | 6 | 7 | 4 | 6 | 1 | 0 | 1 |
| F8 | B 0–2, A 2–7 | 2 | 7 | 6 | 6 | 1 | 1 | 0 |

- F2 finishes A at 2 on a separate worker. F5 also finishes A at 1 if A is first in a **different** tied input order.
- In F3, removing B or removing C individually lets A finish at 4. Both interventions recover the same version. Adding their individual rescue counts would double count it.
- In F7 the isolated worker handles a at 1–3 and A at 3–4. Shared completion is three microseconds later, even though part of the shared backlog at A's arrival belongs to A itself.
- In F8 the isolated completion equals the deadline. Removing B reduces latency but cannot recover the version.

These calculations establish expected results for later executable checks. They provide no estimate of market frequency.
