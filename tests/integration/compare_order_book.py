"""Compare native decoded updates with the independent scan book."""

import random
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python" / "oracle"))
from order_book import Order, ScanBook


class Comparison:
    def __init__(self):
        self.book = ScanBook()
        self.wire = bytearray()
        self.expected = []

    def update(self, message, fields, operation, *args):
        body = message + b"\x00\x01" + bytes(8) + fields
        self.wire.extend(len(body).to_bytes(2, "big") + body)
        try:
            operation(*args)
            result = "ok"
        except ValueError:
            result = "reject"
        orders, bids, asks = self.book.snapshot()
        parts = [result]
        parts.extend(f"{o.order_id}:{o.side}:{o.price_ticks}:{o.shares_qty}" for o in orders)
        for levels in (bids, asks):
            parts.append("|")
            parts.extend(f"{price}:{quantity}" for price, quantity in levels)
        self.expected.append(" ".join(parts))

    def add(self, order, attributed=False):
        fields = struct.pack(">QcI8sI", order.order_id, order.side.encode(), order.shares_qty,
                             b"AAPL    ", order.price_ticks)
        self.update(b"F" if attributed else b"A", fields + (b"ABCD" if attributed else b""),
                    self.book.add, order)

    def execute(self, order_id, qty, priced=False):
        fields = struct.pack(">QIQ", order_id, qty, 0x123456789ABCDEF0)
        self.update(b"C" if priced else b"E", fields + (b"N" + struct.pack(">I", 777) if priced else b""),
                    self.book.execute, order_id, qty)

    def cancel(self, order_id, qty):
        self.update(b"X", struct.pack(">QI", order_id, qty), self.book.cancel, order_id, qty)

    def delete(self, order_id):
        self.update(b"D", struct.pack(">Q", order_id), self.book.delete, order_id)

    def replace(self, old, new, price, qty):
        self.update(b"U", struct.pack(">QQII", old, new, qty, price),
                    self.book.replace, old, new, price, qty)


def hand_history(trace):
    trace.add(Order(7, "B", 100, 50))
    trace.add(Order(8, "B", 100, 30), attributed=True)
    trace.add(Order(9, "S", 102, 20))
    trace.add(Order(8, "S", 105, 3))
    trace.execute(7, 10, priced=True)
    trace.cancel(8, 31)
    trace.cancel(8, 5)
    trace.replace(7, 8, 100, 10)
    trace.replace(7, 7, 100, 10)
    trace.replace(7, 10, 99, 40)
    trace.replace(10, 11, 99, 39)
    trace.delete(7)
    trace.delete(8)
    trace.execute(9, 20)
    trace.delete(11)
    trace.add(Order(1, "S", 103, 0xFFFFFFFF))
    trace.add(Order(2, "S", 103, 0xFFFFFFFF))
    trace.delete(1)
    trace.delete(2)


def generated_history(trace, seed):
    rng = random.Random(seed)
    for next_id in range(1, 81):
        orders = trace.book.snapshot()[0]
        action = rng.randrange(5)
        if action == 0 or not orders:
            trace.add(Order(next_id, rng.choice(("B", "S")), rng.randrange(97, 104),
                            rng.randrange(1, 100)), attributed=bool(next_id % 2))
            continue
        order = rng.choice(orders)
        qty = rng.randint(1, order.shares_qty + 1)
        if action == 1:
            trace.execute(order.order_id, qty, priced=bool(next_id % 2))
        elif action == 2:
            trace.cancel(order.order_id, qty)
        elif action == 3:
            trace.delete(order.order_id)
        else:
            trace.replace(order.order_id, next_id, rng.randrange(97, 104), qty)
    for order in trace.book.snapshot()[0]:
        trace.delete(order.order_id)


def main():
    trace = Comparison()
    hand_history(trace)
    for seed in range(100):
        generated_history(trace, seed)
    result = subprocess.run([sys.argv[1]], input=trace.wire, stdout=subprocess.PIPE, check=True)
    actual = result.stdout.decode().splitlines()
    if len(actual) != len(trace.expected):
        raise AssertionError(f"expected {len(trace.expected)} snapshots, got {len(actual)}")
    for index, (expected, observed) in enumerate(zip(trace.expected, actual), 1):
        if expected != observed:
            raise AssertionError(f"update {index}\nexpected {expected}\nobserved {observed}")
    print(f"Matched {len(actual)} snapshots across the hand trace and 100 seeded histories.")


if __name__ == "__main__":
    main()
