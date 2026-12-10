import pytest
from money import Money


@pytest.mark.parametrize("s,cents", [
    ("12.34", 1234), ("-0.5", -50), ("7", 700), ("0", 0), ("-0", 0),
    ("0.05", 5), ("1.5", 150), ("  3.10 ", 310), ("-12.34", -1234),
    ("1000000", 100000000),
])
def test_parse_valid(s, cents):
    assert Money.parse(s).cents == cents


def test_parse_currency():
    m = Money.parse("1", "EUR")
    assert m == Money(100, "EUR")
    assert Money.parse("1").currency == "USD"


@pytest.mark.parametrize("s", [
    "1.234", "", " ", "abc", "1.", ".5", "+1", "1,00", "--1", "1.2.3", "1e2", "- 1",
])
def test_parse_invalid(s):
    with pytest.raises(ValueError):
        Money.parse(s)


def test_add():
    assert Money(150) + Money(-200) == Money(-50)
    assert Money(1, "EUR") + Money(2, "EUR") == Money(3, "EUR")


def test_add_currency_mismatch():
    with pytest.raises(ValueError):
        Money(1, "USD") + Money(1, "EUR")


def test_allocate_even():
    assert Money(100).allocate([1, 1]) == [Money(50), Money(50)]


def test_allocate_remainder_to_earliest():
    assert [p.cents for p in Money(100).allocate([1, 1, 1])] == [34, 33, 33]
    assert [p.cents for p in Money(5).allocate([1, 1, 1])] == [2, 2, 1]


def test_allocate_ratios():
    assert [p.cents for p in Money(100).allocate([3, 1])] == [75, 25]
    assert [p.cents for p in Money(100).allocate([1, 0])] == [100, 0]


def test_allocate_preserves_currency():
    assert all(p.currency == "EUR" for p in Money(10, "EUR").allocate([1, 2]))


@pytest.mark.parametrize("cents", [0, 1, 99, 100, 101, 12345, -1, -100, -101])
@pytest.mark.parametrize("ratios", [[1], [1, 1, 1], [2, 3, 5], [7, 0, 3], [1] * 7])
def test_allocate_sum_invariant(cents, ratios):
    parts = Money(cents).allocate(ratios)
    assert len(parts) == len(ratios)
    assert sum(p.cents for p in parts) == cents


def test_allocate_negative_amount():
    assert [p.cents for p in Money(-100).allocate([1, 1, 1])] == [-33, -33, -34]


@pytest.mark.parametrize("ratios", [[], [0], [0, 0], [1, -1], [-1, 3]])
def test_allocate_bad_ratios(ratios):
    with pytest.raises(ValueError):
        Money(100).allocate(ratios)


@pytest.mark.parametrize("m,s", [
    (Money(1234), "12.34 USD"), (Money(5), "0.05 USD"), (Money(0), "0.00 USD"),
    (Money(-50), "-0.50 USD"), (Money(-1), "-0.01 USD"), (Money(700, "EUR"), "7.00 EUR"),
])
def test_str(m, s):
    assert str(m) == s


@pytest.mark.parametrize("s", ["12.34", "-0.05", "7.00", "0.00"])
def test_roundtrip(s):
    assert str(Money.parse(s)) == s + " USD"


def test_frozen():
    with pytest.raises(Exception):
        Money(1).cents = 2
