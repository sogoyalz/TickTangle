import unittest

from order_book import Order, ScanBook


class ScanBookTest(unittest.TestCase):
    def test_hand_ledger_after_every_mutation(self):
        book = ScanBook()
        initial = Order(7, "B", 100, 50)
        second = Order(8, "B", 100, 30)
        ask = Order(9, "S", 102, 20)
        first_reduced = Order(7, "B", 100, 40)
        second_reduced = Order(8, "B", 100, 25)
        replacement = Order(10, "B", 99, 40)

        steps = [
            (book.add, (initial,), (initial,), ((100, 50),), ()),
            (book.add, (second,), (initial, second), ((100, 80),), ()),
            (book.add, (ask,), (initial, second, ask), ((100, 80),), ((102, 20),)),
            (book.execute, (7, 10), (first_reduced, second, ask), ((100, 70),), ((102, 20),)),
            (book.cancel, (8, 5), (first_reduced, second_reduced, ask), ((100, 65),), ((102, 20),)),
            (book.replace, (7, 10, 99, 40), (second_reduced, ask, replacement),
             ((100, 25), (99, 40)), ((102, 20),)),
            (book.delete, (8,), (ask, replacement), ((99, 40),), ((102, 20),)),
            (book.execute, (9, 20), (replacement,), ((99, 40),), ()),
        ]
        for index, (operation, arguments, orders, bids, asks) in enumerate(steps, 1):
            with self.subTest(step=index):
                operation(*arguments)
                self.assertEqual(book.snapshot(), (orders, bids, asks))

    def test_rejected_transitions_preserve_state(self):
        book = ScanBook()
        book.add(Order(7, "B", 100, 50))
        book.add(Order(8, "S", 102, 10))
        snapshot = book.snapshot()
        for operation, args in [
            (book.add, (Order(7, "S", 101, 5),)),
            (book.execute, (7, 51)),
            (book.cancel, (7, 0)),
            (book.delete, (9,)),
            (book.replace, (7, 8, 99, 5)),
            (book.replace, (7, 9, 99, 0)),
        ]:
            with self.subTest(operation=operation.__name__, args=args):
                with self.assertRaises(ValueError):
                    operation(*args)
                self.assertEqual(book.snapshot(), snapshot)


if __name__ == "__main__":
    unittest.main()
