import unittest
from skew import CASES, control


class SkewTests(unittest.TestCase):
    def test_x9(self):
        # Aligned waits 0,1,2,3 per worker per period. Disjoint waits 0,1 twice.
        # Heavy worker A runs 0..5, B 5..6, A 6..11, B 11..12.
        expected = {"uniform": (2,16,0,0), "aligned": (3,24,0,0),
                    "disjoint": (1,8,0,0), "heavy": (5,34,2,2)}
        for name, case in CASES.items():
            row = control(*case)
            self.assertEqual((row["jobs"],row["cost"],row["eligible"]), (16,16,8))
            self.assertEqual((row["max_wait"],row["sum_wait"],row["intrinsic"],row["recoverable"]),
                             expected[name], name)
