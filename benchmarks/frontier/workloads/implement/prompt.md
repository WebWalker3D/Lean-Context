Implement customer returns (RMAs) for stockroom.

Add `stockroom/returns.py` with:

* `RETURN_WINDOW_DAYS = 30` and `RESTOCKING_FEE`, a dict of fee rates by
  loyalty tier: standard 15%, silver 10%, gold 5%, platinum 0%
  (as `Decimal` values).
* `ReturnLine` dataclass: `sku`, `quantity`, `refund` (Money, net of fee) and
  `restocking_fee` (Money).
* `ReturnAuthorization` dataclass: `rma_id` (`"RMA-"` followed by six digits,
  unique per process), `order_id`, `lines` (list of `ReturnLine`), `created_at`
  (timezone-aware), `status` (`"authorized"`, later `"received"`), and a
  `refund_total` property (sum of line refunds as Money).
* `authorize_return(order, items, tier, *, now=None) -> ReturnAuthorization`
  where `items` maps SKU (any case) to quantity. Rules:
  - the order must have been delivered: status `delivered` or
    `partially_returned`; otherwise raise `ReturnError`;
  - `now` (default: current UTC time) must be within `RETURN_WINDOW_DAYS` of
    the time the order entered `delivered` (from `order.history`); a return
    exactly 30 days later is allowed, later than that raises `ReturnError`;
  - each SKU must be on the order and the quantity must be positive and not
    exceed the purchased quantity minus units already returned, else
    `ReturnError`; an unknown tier raises `ReturnError`;
  - the gross refund for k of a line's q units is
    `(line subtotal - line discount + line tax) * k / q` as Money (half-up
    cents); the restocking fee is the gross refund times the tier rate; the
    line `refund` is gross minus fee. Order coupons are not deducted;
  - the order records returned units in a new `Order.returned` dict
    (SKU -> units, default empty) and moves to `returned` when every purchased
    unit has been returned, otherwise to `partially_returned`;
  - publish `return.authorized` on the order's event bus with `rma_id` and
    `order_id`.
* `receive_return(rma, inventory, warehouse_code, *, damaged=frozenset())`:
  restock every returned line into that warehouse except SKUs in `damaged`
  (which are not restocked; publish `return.damaged` with `sku` and
  `quantity` for each), set `rma.status = "received"` and publish
  `return.received` on the inventory's bus. Receiving an RMA twice raises
  `ReturnError`.

Also:

* Add `ReturnError` (subclass of `OrderError`) to `stockroom/errors.py`.
* Extend the order state machine with `delivered -> partially_returned |
  returned` and `partially_returned -> partially_returned | returned`.
* Persist `Order.returned` in `storage` and add a `Store.returns` dict
  (rma_id -> ReturnAuthorization) saved under a top-level `"returns"` key.
  Files without `"returns"` or without per-order `"returned"` must still load.
* Add a CLI command `return ORDER_ID SKU:QTY [SKU:QTY ...] [--tier TIER]`
  (default tier `standard`) that authorizes a return for a stored order, saves
  the store and prints JSON `{"rma_id": ..., "refund_total": "12.34",
  "status": <new order status>}`; domain errors exit with status 2.
* Add `reports.returns_summary(rmas)` returning a dict with `count`, `units`,
  `refunds` (Money) and `fees` (Money); an empty input gives zero USD Money.

Write thorough tests for the feature in `tests/test_returns.py`, keep existing
tests passing, and make sure the project's CI check passes:
`python scripts/check.py`.
