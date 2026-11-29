# stockroom

Inventory, pricing and order management for small merchants.

* `stockroom/money.py` — exact decimal money with currencies
* `stockroom/catalog.py` — products and SKU validation
* `stockroom/inventory.py` — warehouses, stock levels, reservations
* `stockroom/pricing.py` — price rules, coupons and the pricing pipeline
* `stockroom/tax.py` — regional tax rates
* `stockroom/orders.py` — orders and the order lifecycle
* `stockroom/fulfillment.py` — warehouse allocation and shipping
* `stockroom/customers.py` — customers and loyalty tiers
* `stockroom/reports.py` — sales and inventory reports
* `stockroom/storage.py` — JSON persistence
* `stockroom/cli.py` — command line interface

## Development

    python -m pytest            # unit tests
    python scripts/check.py     # tests + static checks used by CI
