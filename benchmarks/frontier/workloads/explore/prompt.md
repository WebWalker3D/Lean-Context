Retire two legacy APIs in stockroom. Both are used in several places across the
package, so first find every caller and every affected test.

1. Remove the deprecated `Money.amount` float property. Nothing in `stockroom/`
   may use binary floats for money any more:
   * `reports.sales_summary` returns `revenue`, `average_order` and every
     `by_category` value as `Decimal`, quantized to cents with half-up rounding
     (e.g. an average of 94.73 over 2 orders is `Decimal("47.37")`; an empty
     summary reports `Decimal("0.00")`).
   * `reports.inventory_valuation` returns `Decimal` values.
   * `storage` writes money as `{"amount": "19.99", "currency": "USD"}` (the
     amount is a string) and still loads files whose amounts are legacy JSON
     numbers. Keep `FORMAT_VERSION` unchanged.
   * The CLI `quote --json` and `sales` commands emit money values as plain
     decimal strings without currency symbols, such as `"81.73"`; text output
     is unchanged.

2. Make SKU lookups strict. `Catalog.lookup(sku)` must raise a new
   `UnknownSKU` error (defined in `stockroom/errors.py`, subclassing both
   `StockroomError` and `KeyError`, with a `.sku` attribute) when the SKU is not
   listed or is malformed. Add `Catalog.get(sku)` which returns `None` instead.
   `sku in catalog` keeps working. Callers keep their current observable
   behaviour: `Order.add_line`/`Order.price` raise `OrderError` (chained from
   `UnknownSKU`) for unknown SKUs, shipping weight and reports still skip or
   label unknown SKUs, and the CLI still reports `Unknown SKU` with exit 2.

Update the existing tests for the new behaviour and add tests for it. The full
suite must pass with `python -m pytest`.

Finally create `IMPACT.md` in the repository root with two sections,
`## Source` and `## Tests`, listing (one repository-relative path per line,
as a `- ` bullet) every module under `stockroom/` that you changed, and every
test module that you changed or that exercises the changed behaviour.
