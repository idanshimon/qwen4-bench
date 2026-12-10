import pytest
from money import Money


@pytest.mark.parametrize("s,cents", [
    ("12.34", 1234), ("-0.5", -50), ("7", 700), ("0", 0), ("-0", 0),
    ("0.01", 1), ("1.1", 110), ("  3.25  ", 325), ("-12.34", -1234),
    ("007.05", 705), ("123456789.99", 12345678999),
])
def test_parse_valid(s, cents):
    assert Money.parse(s) == Money(cents, "USD")


def test_parse_currency():
    m = Money.parse("1.00", "EUR")
    assert m.cents == 100 and m.currency == "EUR"


@pytest.mark.parametrize("s", [
    "", "  ", "1.234", "abc", "1.", ".5", "+1", "1,00", "--1", "1.2.3",
    "1e2", "$1", "- 1", "1 .5",
])
def test_parse_invalid(s):
    with pytest.raises(ValueError):
        Money.parse(s)


def test_add():
    assert Money(150) + Money(275) == Money(425)
    assert Money(100) + Money(-250) == Money(-150)
    assert Money(5, "EUR") + Money(0, "EUR") == Money(5, "EUR")


def test_add_currency_mismatch():
    with pytest.raises(ValueError):
        Money(1, "USD") + Money(1, "EUR")


def test_immutable():
    with pytest.raises(Exception):
        Money(1).cents = 2


@pytest.mark.parametrize("cents,ratios,expected", [
    (100, [1, 1, 1], [34, 33, 33]),
    (101, [1, 1, 1], [34, 34, 33]),
    (100, [1], [100]),
    (100, [3, 7], [30, 70]),
    (5, [1, 1, 1, 1, 1, 1], [1, 1, 1, 1, 1, 0]),
    (0, [1, 2], [0, 0]),
    (100, [1, 0, 1], [50, 0, 50]),
    (-100, [1, 1, 1], [-33, -33, -34]),
])
def test_allocate(cents, ratios, expected):
    parts = Money(cents, "GBP").allocate(ratios)
    assert [p.cents for p in parts] == expected
    assert all(p.currency == "GBP" for p in parts)
    assert sum(p.cents for p in parts) == cents


@pytest.mark.parametrize("cents", [0, 1, 7, 99, 100, 1001, 99999, -1, -101])
@pytest.mark.parametrize("ratios", [[1], [1, 1], [1, 2, 3], [5, 0, 5], [7, 11, 13, 17]])
def test_allocate_total_preserved(cents, ratios):
    assert sum(p.cents for p in Money(cents).allocate(ratios)) == cents


@pytest.mark.parametrize("ratios", [[], [0], [0, 0], [1, -1], [-1, 2], [-1]])
def test_allocate_bad_ratios(ratios):
    with pytest.raises(ValueError):
        Money(100).allocate(ratios)


@pytest.mark.parametrize("cents,cur,text", [
    (1234, "USD", "12.34 USD"), (5, "USD", "0.05 USD"), (0, "USD", "0.00 USD"),
    (-50, "USD", "-0.50 USD"), (-1, "EUR", "-0.01 EUR"), (700, "JPY", "7.00 JPY"),
    (100000, "USD", "1000.00 USD"),
])
def test_str(cents, cur, text):
    assert str(Money(cents, cur)) == text


@pytest.mark.parametrize("s", ["12.34", "-0.5", "7", "0.01", "-99.99"])
def test_parse_str_roundtrip(s):
    m = Money.parse(s)
    assert Money.parse(str(m).split()[0]) == m
