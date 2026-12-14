import unittest

from inspect_sample import Snapshot
from merge_samples import summarize


def quote(row, arrival, bid, mask="valid_snapshot"):
    return Snapshot(row, arrival, 1, mask, bid, 200)


class MergeScoringTests(unittest.TestCase):
    def test_last_group_row_is_the_barrier_and_masked_rows_still_cost_work(self):
        streams = {
            "A": [quote(1, 0, 100), quote(2, 2, 101), quote(3, 2, 101), quote(4, 7, 102)],
            "B": [quote(1, 1, 110, "cross_trade_message")],
        }
        shared = summarize(streams, service_ticks=2, owners={"A": 0, "B": 0})
        dedicated = summarize(streams, service_ticks=2, owners={"A": 0, "B": 1})
        self.assertEqual(shared["order_sha256"], dedicated["order_sha256"])
        self.assertEqual(shared["rows"], 5)
        result = shared["symbols"]["A"]
        self.assertEqual(result["sum_lifetimes_ticks"], 5)
        self.assertEqual(result["versions_censored"], 1)
        self.assertEqual(result["queue"], {
            "scored": 1, "expired": 1, "intrinsic": 0, "isolation_recoverable": 1,
        })
        self.assertEqual(dedicated["symbols"]["A"]["queue"]["expired"], 0)
        self.assertEqual(shared["symbols"]["B"]["queue"]["scored"], 0)

    def test_boundary_censors_previous_version_even_at_unchanged_price(self):
        streams = {"A": [
            quote(1, 0, 100), quote(2, 1, 101), quote(3, 2, 101, "trading_state_message"),
            quote(4, 3, 101), quote(5, 4, 102), quote(6, 5, 103),
        ]}
        result = summarize(streams, service_ticks=1, owners={"A": 0})["symbols"]["A"]
        self.assertEqual(result["versions_created"], 3)
        self.assertEqual(result["versions_censored"], 2)
        self.assertEqual(result["queue"], {
            "scored": 1, "expired": 1, "intrinsic": 1, "isolation_recoverable": 0,
        })
