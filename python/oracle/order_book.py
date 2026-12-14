"""Scan-based reference for displayed orders in one instrument and session."""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Order:
    order_id: int
    side: str
    price_ticks: int
    shares_qty: int

    def __post_init__(self):
        if self.side not in ("B", "S") or self.price_ticks < 0 or self.shares_qty <= 0:
            raise ValueError("invalid displayed order")


class ScanBook:
    def __init__(self):
        self._orders = {}

    def add(self, order):
        if order.order_id in self._orders:
            raise ValueError("duplicate live order")
        self._orders[order.order_id] = order

    def execute(self, order_id, executed_qty):
        self._reduce(order_id, executed_qty)

    def cancel(self, order_id, canceled_qty):
        self._reduce(order_id, canceled_qty)

    def delete(self, order_id):
        self._require_order(order_id)
        del self._orders[order_id]

    def replace(self, old_id, new_id, price_ticks, shares_qty):
        old = self._require_order(old_id)
        if new_id in self._orders:
            raise ValueError("replacement order ID is already live")
        new = Order(new_id, old.side, price_ticks, shares_qty)
        self._orders[new_id] = new
        del self._orders[old_id]

    def snapshot(self):
        """Return sorted live orders, descending bids, and ascending asks."""
        orders = tuple(sorted(self._orders.values(), key=lambda order: order.order_id))
        bids, asks = {}, {}
        for order in orders:
            levels = bids if order.side == "B" else asks
            levels[order.price_ticks] = levels.get(order.price_ticks, 0) + order.shares_qty
        return orders, tuple(sorted(bids.items(), reverse=True)), tuple(sorted(asks.items()))

    def _require_order(self, order_id):
        if order_id not in self._orders:
            raise ValueError("unknown live order")
        return self._orders[order_id]

    def _reduce(self, order_id, quantity):
        order = self._require_order(order_id)
        if not 0 < quantity <= order.shares_qty:
            raise ValueError("invalid order reduction")
        remaining = order.shares_qty - quantity
        if remaining:
            self._orders[order_id] = replace(order, shares_qty=remaining)
        else:
            del self._orders[order_id]
