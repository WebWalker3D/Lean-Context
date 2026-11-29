import json

from stockroom.cli import main


def run(tmp_path, *args):
    return main(["--store", str(tmp_path / "store.json"), *args])


def test_add_list_receive_quote(tmp_path, capsys):
    assert run(tmp_path, "add-product", "toy-0001", "Wooden train", "24.99", "--category", "toys") == 0
    assert run(tmp_path, "add-product", "BOK-0042", "Field guide", "31.75", "--category", "books") == 0
    assert run(tmp_path, "list") == 0
    out = capsys.readouterr().out
    assert "TOY-0001\tWooden train\t24.99\ttoys" in out
    assert run(tmp_path, "receive", "WEST", "toy-0001", "4") == 0
    assert "on hand 4" in capsys.readouterr().out
    assert run(tmp_path, "quote", "--region", "US-CA", "--json", "TOY-0001:2", "BOK-0042") == 0
    data = json.loads(capsys.readouterr().out)
    assert data == {"subtotal": "81.73", "discounts": "0.00", "tax": "5.92", "total": "87.65"}


def test_quote_text(tmp_path, capsys):
    run(tmp_path, "add-product", "TOY-0001", "Wooden train", "24.99")
    capsys.readouterr()
    assert run(tmp_path, "quote", "--region", "US-TX", "TOY-0001") == 0
    assert capsys.readouterr().out.splitlines()[-1] == "Total $26.55"


def test_errors_exit_2(tmp_path, capsys):
    assert run(tmp_path, "receive", "WEST", "ZZZ-0000", "1") == 2
    assert "Unknown SKU" in capsys.readouterr().err
    assert run(tmp_path, "quote", "--region", "US-CA", "ZZZ-0000") == 2


def test_sales_empty(tmp_path, capsys):
    assert run(tmp_path, "sales") == 0
    assert json.loads(capsys.readouterr().out)["orders"] == 0
