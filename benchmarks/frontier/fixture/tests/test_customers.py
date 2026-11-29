import pytest

from stockroom.customers import Customer, CustomerDirectory, tier_for_spend
from stockroom.errors import ValidationError
from stockroom.money import Money


@pytest.mark.parametrize("spend,tier", [
    ("0", "standard"), ("499.99", "standard"), ("500", "silver"), ("2499.99", "silver"),
    ("2500", "gold"), ("10000", "platinum"),
])
def test_tier_for_spend(spend, tier):
    assert tier_for_spend(Money(spend)) == tier


def test_record_purchase_promotes():
    c = Customer("C1", "Ada", "ada@example.com", "US-CA")
    c.record_purchase(Money("600"))
    assert c.tier == "silver"
    c.record_purchase(Money("2000"))
    assert c.tier == "gold"
    assert c.lifetime_spend == Money("2600")


@pytest.mark.parametrize("email", ["nope", "a@b", "x y@z.com"])
def test_invalid_email(email):
    with pytest.raises(ValidationError):
        Customer("C1", "Ada", email, "US-CA")


def test_invalid_tier():
    with pytest.raises(ValidationError):
        Customer("C1", "Ada", "ada@example.com", "US-CA", tier="diamond")


def test_directory():
    d = CustomerDirectory([Customer("C2", "B", "b@example.com", "GB", "gold"),
                           Customer("C1", "A", "a@example.com", "GB", "gold")])
    assert [c.customer_id for c in d.in_tier("gold")] == ["C1", "C2"]
    assert d.get("C1").name == "A"
    with pytest.raises(ValidationError):
        d.get("C9")
    with pytest.raises(ValidationError):
        d.add(Customer("C1", "A", "a@example.com", "GB"))
    assert len(d) == 2
