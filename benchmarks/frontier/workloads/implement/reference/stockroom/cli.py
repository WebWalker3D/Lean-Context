"""Command line interface: ``python -m stockroom --store FILE COMMAND``."""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
import sys

from .catalog import Product
from .errors import StockroomError
from .inventory import Warehouse
from .money import Money
from .orders import Order
from . import reports, returns, storage


def _parse_items(values):
    items = []
    for value in values:
        sku, _, qty = value.partition(":")
        items.append((sku, int(qty or 1)))
    return items


def cmd_add_product(store, args):
    store.catalog.add(Product(args.sku, args.name, Money(Decimal(args.price), args.currency),
                              args.category, args.weight))
    store.save()
    print(f"Added {args.sku.upper()}")


def cmd_list(store, args):
    for product in store.catalog:
        print(f"{product.sku}\t{product.name}\t{product.price.amount:.2f}\t{product.category}")


def cmd_receive(store, args):
    code = args.warehouse
    if code not in store.inventory.warehouses:
        store.inventory.add_warehouse(Warehouse(code, args.region or "US-CA"))
    if store.catalog.lookup(args.sku) is None:
        raise StockroomError(f"Unknown SKU {args.sku}")
    store.inventory.warehouses[code].receive(args.sku.upper(), args.quantity)
    store.save()
    print(f"{code}: {args.sku.upper()} on hand {store.inventory.warehouses[code].level(args.sku.upper()).on_hand}")


def cmd_quote(store, args):
    order = Order(args.customer, args.region)
    for sku, quantity in _parse_items(args.items):
        order.add_line(store.catalog, sku, quantity)
    quote = order.price(store.catalog)
    if args.json:
        print(json.dumps({"subtotal": quote.subtotal.amount, "discounts": quote.discounts.amount,
                          "tax": quote.tax.amount, "total": quote.grand_total.amount}))
    else:
        print(f"Subtotal {quote.subtotal}\nDiscounts {quote.discounts}\nTax {quote.tax}\nTotal {quote.grand_total}")


def cmd_sales(store, args):
    summary = reports.sales_summary(list(store.orders.values()), store.catalog)
    print(json.dumps(summary.__dict__, sort_keys=True))


def cmd_return(store, args):
    order = store.orders.get(args.order_id)
    if order is None:
        raise StockroomError(f"Unknown order {args.order_id}")
    items = {}
    for sku, quantity in _parse_items(args.items):
        items[sku] = items.get(sku, 0) + quantity
    rma = returns.authorize_return(order, items, args.tier)
    store.returns[rma.rma_id] = rma
    store.save()
    print(json.dumps({"rma_id": rma.rma_id, "refund_total": str(rma.refund_total.to_decimal()),
                      "status": order.status}))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stockroom")
    parser.add_argument("--store", type=Path, default=Path("stockroom.json"))
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add-product")
    add.add_argument("sku")
    add.add_argument("name")
    add.add_argument("price")
    add.add_argument("--currency", default="USD")
    add.add_argument("--category", default="general")
    add.add_argument("--weight", type=int, default=0)
    add.set_defaults(func=cmd_add_product)
    sub.add_parser("list").set_defaults(func=cmd_list)
    receive = sub.add_parser("receive")
    receive.add_argument("warehouse")
    receive.add_argument("sku")
    receive.add_argument("quantity", type=int)
    receive.add_argument("--region")
    receive.set_defaults(func=cmd_receive)
    quote = sub.add_parser("quote")
    quote.add_argument("--customer", default="walk-in")
    quote.add_argument("--region", required=True)
    quote.add_argument("--json", action="store_true")
    quote.add_argument("items", nargs="+")
    quote.set_defaults(func=cmd_quote)
    sub.add_parser("sales").set_defaults(func=cmd_sales)
    ret = sub.add_parser("return")
    ret.add_argument("order_id")
    ret.add_argument("items", nargs="+")
    ret.add_argument("--tier", default="standard")
    ret.set_defaults(func=cmd_return)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        store = storage.Store.load(args.store)
        args.func(store, args)
    except StockroomError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
