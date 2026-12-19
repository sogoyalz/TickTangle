"""Build the offline demo's deterministic ITCH 5.0 sessions. Run with python3."""

import base64
from itertools import count
import json
from pathlib import Path
from random import Random
from struct import pack


SECOND = 1_000_000_000
START = (9 * 3600 + 30 * 60) * SECOND
SYMBOLS = {1: (b"AAPL    ", 22800), 2: (b"MSFT    ", 41500), 3: (b"NVDA    ", 13500)}
DEPTH = 8
TICKS_PER_CENT = 100
SAMPLES = Path(__file__).with_name("samples.js")

# AAPL's broad path in cents at seven-second intervals. The other books share
# some of the drift but have their own order flow, volatility and turning points.
PROFILES = {
    "open": (
        "Opening bell", "An early rally pauses twice before buyers push through the morning high.",
        [0, 13, 27, 18, 38, 45, 33, 40, 36, 55, 74, 67, 58, 76, 88, 82, 71, 84, 97, 94, 108],
    ),
    "burst": (
        "Queue burst", "Synchronized order bursts hit AAPL and NVDA during a sharp breakout and reversal.",
        [0, 9, 5, 21, 16, 43, 67, 60, 79, 56, 37, 51, 49, 75, 98, 91, 78, 89, 111, 101, 94],
    ),
    "calm": (
        "Quiet session", "Light trading and a steady climb with short pullbacks and occasional bursts.",
        [0, 4, 10, 7, 15, 21, 17, 12, 19, 24, 23, 31, 26, 34, 40, 39, 35, 41, 45, 43, 49],
    ),
}


def frame(time, kind, locate, fields):
    header = pack(">cHH", kind, locate, 0) + time.to_bytes(6, "big")
    return pack(">H", len(header) + len(fields)) + header + fields


class Book:
    """One displayed order per level. Prices stay in cents until encoding."""

    def __init__(self, locate, events, order_ids, matches, rng):
        self.locate = locate
        self.symbol, self.mid = SYMBOLS[locate]
        self.events = events
        self.order_ids = order_ids
        self.matches = matches
        self.rng = rng
        self.orders = {}
        self.time = START + 1000 * locate
        for distance in range(1, DEPTH + 1):
            for side in (-1, 1):
                self.post(side, self.mid + side * distance)
                self.time += 5000

    def emit(self, kind, fmt, *fields):
        self.events.append((self.time, kind, self.locate, pack(">" + fmt, *fields)))

    def post(self, side, price, old_price=None):
        ref = next(self.order_ids)
        size = self.rng.randrange(3, 19) * 50 + self.rng.choice((0, 0, 25))
        ticks = price * TICKS_PER_CENT
        if old_price is None:
            direction = b"B" if side < 0 else b"S"
            fields = (ref, direction, size, self.symbol, ticks)
            if self.rng.random() < 0.25:
                self.emit(b"F", "QcI8sI4s", *fields, b"DEMO")
            else:
                self.emit(b"A", "QcI8sI", *fields)
        else:
            old, _ = self.orders.pop(old_price)
            self.emit(b"U", "QQII", old, ref, size, ticks)
        self.orders[price] = ref, size

    def move(self, target, gap):
        # Widen first, then tighten. Each pair of replacements rolls both
        # ladders one cent while preserving depth and a positive spread.
        while self.mid != target:
            step = 1 if target > self.mid else -1
            self.post(step, self.mid + step * (DEPTH + 1), self.mid + step)
            self.time += gap
            self.post(-step, self.mid, self.mid - step * DEPTH)
            self.time += gap
            self.mid += step

    def trade(self, touch, volume):
        match = next(self.matches)
        size = max(5, round(self.rng.choice((25, 50, 75, 100, 100, 150, 200, 300)) * volume))
        if not touch and self.rng.random() < 0.75:
            self.emit(b"P", "QcI8sIQ", 0, b"B", size, self.symbol, self.mid * TICKS_PER_CENT, match)
            return
        price = self.mid + (touch or self.rng.choice((-1, 1)))
        ref, available = self.orders[price]
        size = min(size, available - 25)
        if touch:
            self.emit(b"E", "QIQ", ref, size, match)
        else:
            self.emit(b"C", "QIQcI", ref, size, match, b"Y", self.mid * TICKS_PER_CENT)
        self.orders[price] = ref, available - size
        if available - size < 125:
            self.time += 750
            self.post(price - self.mid, price, price)

    def refresh(self):
        """Cancel part of a deeper order and refresh it with a new order."""
        side = self.rng.choice((-1, 1))
        price = self.mid + side * self.rng.randint(2, DEPTH)
        ref, size = self.orders.pop(price)
        self.emit(b"X", "QI", ref, size // 3)
        self.time += 700
        self.post(side, price)
        self.time += 500
        self.emit(b"D", "Q", ref)

    def candle(self, second, change, intensity, quiet, slots):
        rng = self.rng
        start = self.mid
        end = start + change
        direction = 1 if change > 0 else -1 if change < 0 else rng.choice((-1, 1))
        wick = (0, 0, 0, 1) if quiet else (0, 0, 0, 0, 1, 1, 2, 2)
        first = start - direction * rng.choice(wick)
        last = end + direction * rng.choice(wick)
        # Reserve the open, two excursions and close. Extra prints fill
        # different points of the move, with the busiest bars trading most.
        path = {
            0: (start, rng.choice((0, 0, 0, -1, 1))),
            2: (first, rng.choice((-direction, -direction, -direction, 0))),
            6: (last, rng.choice((direction, direction, direction, 0))),
            7: (end, 0),
        }
        for slot in (1, 3, 4, 5):
            if rng.random() < intensity:
                mid = start if slot == 1 else round(first + (last - first) * (slot - 2) / 4)
                path[slot] = (mid, rng.choice((-1, 0, 1)))

        volume = rng.uniform(0.5, 1.5) * (0.4 + intensity + abs(change) / 12)
        for slot in sorted(path):
            time, gap = slots[slot]
            if gap:
                self.time = time + rng.randrange(100)
            else:
                self.time = time + rng.randrange(30_000_000)
                gap = rng.randint(950, 2600)
            target, touch = path[slot]
            self.move(target, gap)
            self.trade(touch, volume)
        if rng.random() < intensity * 0.6:
            self.time = START + second * SECOND + 980_000_000 + rng.randrange(1_000_000)
            self.refresh()


def session(key, seed, paired=False):
    rng = Random(seed)
    events = [(START, b"S", 0, b"O"), (START + 1, b"S", 0, b"S")]
    # Nasdaq Global Select common stock, normal status, 100-share round lot.
    directory = pack(">2sI9sIc", b"QN", 100, b"NC  PNN1N", 0, b"N")
    for locate, (symbol, _) in SYMBOLS.items():
        events.append((START + 2, b"R", locate, symbol + directory))
        events.append((START + 3, b"H", locate, symbol + b"T     "))
    events.append((START + 4, b"S", 0, b"Q"))
    order_ids, matches = count(1), count(1)
    books = [Book(loc, events, order_ids, matches, rng) for loc in SYMBOLS]
    anchors = PROFILES[key][2]
    quiet = key == "calm"
    for second in range(140):
        segment, offset = divmod(second, 7)
        drift = (anchors[segment + 1] - anchors[segment]) / 7
        target = anchors[segment] + drift * (offset + 1)
        if key == "burst":
            intensity = 0.92 if 26 <= second < 73 or 84 <= second < 105 else 0.54
        elif quiet:
            intensity = 0.14
        else:
            intensity = 0.72 if second < 25 else 0.49

        # Some slots align the instruments. At 300 ns service a gap of
        # 350-525 ns can support one book, but two sharing a worker can miss.
        # Faster sequences miss even on an otherwise idle worker.
        slots = []
        for slot in range(8):
            time = START + second * SECOND + slot * 125_000_000 + rng.randrange(5_000_000, 65_000_000)
            gap = 0
            if rng.random() < intensity:
                gap = rng.randint(80, 260) if rng.random() < 0.23 else rng.randint(350, 525)
            slots.append((time, gap))
        for book in books:
            noise = rng.gauss(0, 0.95 if quiet else 1.85)
            if book.locate == 1:
                error = SYMBOLS[1][1] + target - book.mid
                change = round(drift + 0.42 * (error - drift) + noise)
            else:
                change = round((0.65 if book.locate == 2 else 0.9) * drift + noise)
            book.candle(second, change, intensity, quiet, slots)
            # Touch the inside bid and withdraw it repeatedly after the
            # ordinary ladder refresh. Keep the two original sides intact.
            if paired:
                group = (17, 48, 81, 115) if seed == 170 else (24, 55, 87, 122)
                solo = (9, 31, 60, 76, 99, 129)
                if (second in group and book.locate in (1, 3)) or (second in solo and book.locate == 2):
                    book.time = START + second * SECOND + 990_002_000 + book.locate * 20
                    for _ in range(110):
                        ref = next(order_ids)
                        book.emit(b"A", "QcI8sI", ref, b"B", 100, book.symbol, book.mid * TICKS_PER_CENT)
                        book.time += 390
                        book.emit(b"D", "Q", ref)
                        book.time += 390

    end = START + 140 * SECOND
    events.extend((end - 3 + i, b"S", 0, event) for i, event in enumerate((b"M", b"E", b"C")))
    events.sort(key=lambda event: event[0])
    assert len(events) < 9000, len(events)
    return b"".join(frame(*event) for event in events)


def main():
    samples = [
        dict(id=key, name=name, description=description,
             data=base64.b64encode(session(key, seed)).decode("ascii"))
        for seed, (key, (name, description, _)) in enumerate(PROFILES.items(), 101)
    ]
    for key, name, seed in (("pair_train", "Burst training", 170), ("pair_test", "Paired bursts", 171)):
        samples.append(dict(id=key, name=name, description=(
            "Training fixture with repeated overlapping AAPL and NVDA bursts." if seed == 170 else
            "Replay the same synthetic burst pattern at different times with new background traffic."),
            data=base64.b64encode(session("calm", seed, paired=True)).decode("ascii")))
    SAMPLES.write_text("window.TICK_SAMPLES = " + json.dumps(samples, indent=2) + ";\n", encoding="ascii")


if __name__ == "__main__":
    main()
