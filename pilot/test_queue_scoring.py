import unittest

from queue_scoring import Job, fifo_completions, score_version


class QueueScoringTests(unittest.TestCase):
    def target(self, rows, deadline, owners=None):
        if owners is None:
            owners = {symbol: 0 for symbol, _, _ in rows}
        completions = list(fifo_completions((Job(*row) for row in rows), owners))
        completion = completions[-1]
        return completion, score_version(completion, deadline)

    def test_hand_oracle(self):
        fixtures = (
            ("F1", [("A", 1, 1)], 6, (1, 2, 2), (False, False, False)),
            ("F2", [("B", 0, 8), ("A", 1, 1)], 6, (8, 9, 2), (True, False, True)),
            ("F3", [("B", 0, 3), ("C", 0, 3), ("A", 1, 1)], 5, (6, 7, 2), (True, False, True)),
            ("F4", [("A", 0, 8), ("A", 1, 1)], 6, (8, 9, 9), (True, True, False)),
            ("F5", [("B", 0, 4), ("A", 0, 1)], 5, (4, 5, 1), (True, False, True)),
            ("F6", [("B", 0, 3), ("A", 4, 1)], 6, (4, 5, 5), (False, False, False)),
            ("F7", [("B", 0, 4), ("A", 1, 2), ("A", 3, 1)], 6, (6, 7, 4), (True, False, True)),
            ("F8", [("B", 0, 2), ("A", 1, 5)], 6, (2, 7, 6), (True, True, False)),
        )
        for fixture, rows, deadline, expected_clock, expected_score in fixtures:
            with self.subTest(fixture=fixture):
                completion, score = self.target(rows, deadline)
                self.assertEqual(completion[1:], expected_clock)
                self.assertEqual(score, expected_score)
                self.assertEqual(score.expired, score.intrinsic + score.isolation_recoverable)

                dedicated = {symbol: symbol for symbol, _, _ in rows}
                dedicated_completion, dedicated_score = self.target(rows, deadline, dedicated)
                self.assertEqual(dedicated_completion.shared_finish, completion.isolated_finish)
                self.assertFalse(dedicated_score.isolation_recoverable)

    def test_rival_removal(self):
        for rival in ("B", "C"):
            with self.subTest(rival=rival):
                rows = [(rival, 0, 3), ("A", 1, 1)]
                completion, score = self.target(rows, 5)
                self.assertEqual(completion.shared_finish, 4)
                self.assertFalse(score.expired)
                self.assertTrue(self.target(rows, 4)[1].expired)
        self.assertFalse(self.target([("A", 1, 1)], 4)[1].expired)

    def test_supplied_tie_order(self):
        jobs = [Job("A", 0, 1), Job("B", 0, 4)]
        first, second = fifo_completions(jobs, {"A": 0, "B": 0})
        self.assertEqual(first.shared_finish, 1)
        self.assertEqual(second.shared_start, 1)
        self.assertFalse(score_version(first, 5).expired)

    def test_zero_service_still_waits_and_missing_successor_is_censored(self):
        completion, score = self.target([("B", 0, 3), ("A", 1, 0)], None)
        self.assertEqual(completion[1:], (3, 3, 1))
        self.assertIsNone(score)

    def test_invalid_job_inputs(self):
        cases = (
            ([Job("A", -1, 1)], {"A": 0}),
            ([Job("A", 1, -1)], {"A": 0}),
            ([Job("A", 1, 0.5)], {"A": 0}),
            ([Job("A", 1, 1), Job("B", 0, 1)], {"A": 0, "B": 1}),
            ([Job("A", 1, 1)], {}),
        )
        for jobs, owners in cases:
            with self.subTest(jobs=jobs, owners=owners):
                with self.assertRaises(ValueError):
                    list(fifo_completions(jobs, owners))

    def test_invalid_successor(self):
        completion, _ = self.target([("A", 3, 1)], None)
        for successor in (2, 3, 3.5):
            with self.subTest(successor=successor):
                with self.assertRaises(ValueError):
                    score_version(completion, successor)
