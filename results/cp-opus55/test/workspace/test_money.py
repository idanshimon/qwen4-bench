import dataclasses

import pytest

from money import Money


# ---------- parse ----------

@pytest.mark.parametrize(
    "s, cents",
    [
        ("12.34", 1234),
        ("-0.5", -50),
        ("7", 700),
        ("0", 0),
        ("-0", 0),
        ("0.00", 0),
        ("0.01", 1),
        ("-0.01", -1),
        ("1.5", 150),
        ("1.05", 105),
        ("1.50", 150),
        ("007.10", 710),
        ("-12.34", -1234),
        ("123456789012.99", 12345678901299),
        ("  3.25  ", 325),
        ("\t42\n", 4200),
    ],
)
def test_parse_valid(s, cents):
    m = Money.parse(s)
    assert m.cents == cents
    assert m.currency == "USD"


def test_parse_custom_currency():
    assert Money.parse("1.23", "EUR") == Money(123, "EUR")


def test_parse_negative_zero_is_zero():
    assert Money.parse("-0.00") == Money(0)


@pytest.mark.parametrize(
    "s",
    [
        "",
        "   ",
        "1.234",      # too many decimals
        "0.001",
        "1.",         # no fractional digits
        ".5",         # no whole part
        "+1",         # explicit plus not accepted
        "--1",
        "1-",
        "1,000",
        "1,5",
        "1 000",
        "1.2.3",
        "abc",
        "$1",
        "1e2",
        "1.5 USD",
        "- 1",
    ],
)
def test_parse_invalid_raises(s):
    with pytest.raises(ValueError, match="bad amount"):
        Money.parse(s)


# ---------- __add__ ----------

def test_add_same_currency():
    assert Money(150) + Money(275) == Money(425)


def test_add_with_negative_and_zero():
    assert Money(100) + Money(-250) == Money(-150)
    assert Money(100) + Money(0) == Money(100)


def test_add_preserves_currency():
    r = Money(1, "EUR") + Money(2, "EUR")
    assert r == Money(3, "EUR")


def test_add_does_not_mutate_operands():
    a, b = Money(1), Money(2)
    a + b
    assert a == Money(1) and b == Money(2)


def test_add_currency_mismatch_raises():
    with pytest.raises(ValueError, match="currency mismatch"):
        Money(1, "USD") + Money(1, "EUR")


def test_add_parsed_values_exact():
    # 0.1 + 0.2 must be exact (no float error)
    assert Money.parse("0.1") + Money.parse("0.2") == Money.parse("0.3")


# ---------- allocate ----------

def cents(parts):
    return [p.cents for p in parts]


@pytest.mark.parametrize(
    "amount, ratios, expected",
    [
        (100, [1, 1], [50, 50]),
        (100, [1, 1, 1], [34, 33, 33]),
        (101, [1, 1, 1], [34, 34, 33]),
        (5, [1, 1, 1], [2, 2, 1]),
        (100, [70, 30], [70, 30]),
        (5, [3, 7], [2, 3]),          # 1.5 -> 1, 3.5 -> 3, rem 1 to first
        (1, [1, 1, 1], [1, 0, 0]),
        (0, [1, 2, 3], [0, 0, 0]),
        (100, [1], [100]),
        (100, [5], [100]),
        (1000, [1, 2, 3, 4], [100, 200, 300, 400]),
    ],
)
def test_allocate(amount, ratios, expected):
    parts = Money(amount).allocate(ratios)
    assert cents(parts) == expected
    assert sum(cents(parts)) == amount


def test_allocate_preserves_currency():
    parts = Money(100, "JPY").allocate([1, 1, 1])
    assert all(p.currency == "JPY" for p in parts)
    assert len(parts) == 3


def test_allocate_with_zero_ratio_gets_nothing_when_exact():
    assert cents(Money(100).allocate([0, 1, 1])) == [0, 50, 50]
    assert cents(Money(100).allocate([1, 0])) == [100, 0]


def test_allocate_negative_amount_total_preserved():
    parts = Money(-100).allocate([1, 1, 1])
    assert sum(cents(parts)) == -100
    assert max(cents(parts)) - min(cents(parts)) <= 1


@pytest.mark.parametrize("amount", [-101, -7, -1, 0, 1, 7, 99, 100, 101, 12345, 10**12 + 7])
@pytest.mark.parametrize(
    "ratios", [[1], [1, 1], [1, 1, 1], [3, 7], [1, 2, 3, 4], [2, 0, 5], [1] * 13, [999, 1]]
)
def test_allocate_total_always_equals_self(amount, ratios):
    parts = Money(amount, "GBP").allocate(ratios)
    assert len(parts) == len(ratios)
    total = sum(parts[1:], parts[0])
    assert total == Money(amount, "GBP")


def test_allocate_remainder_goes_to_earliest_parts():
    # Equal ratios: earliest parts get the extra cents, never later ones.
    parts = cents(Money(1003).allocate([1] * 5))
    assert parts == [201, 201, 201, 200, 200]
    assert parts == sorted(parts, reverse=True)


@pytest.mark.parametrize("ratios", [[], [0], [0, 0, 0], [-1, 1], [1, -1], [-1], [2, -1]])
def test_allocate_bad_ratios_raise(ratios):
    with pytest.raises(ValueError, match="bad ratios"):
        Money(100).allocate(ratios)


def test_allocate_does_not_mutate_input():
    ratios = [1, 2]
    Money(10).allocate(ratios)
    assert ratios == [1, 2]


# ---------- __str__ ----------

@pytest.mark.parametrize(
    "m, s",
    [
        (Money(1234), "12.34 USD"),
        (Money(700), "7.00 USD"),
        (Money(0), "0.00 USD"),
        (Money(1), "0.01 USD"),
        (Money(10), "0.10 USD"),
        (Money(-50), "-0.50 USD"),
        (Money(-1), "-0.01 USD"),
        (Money(-1234), "-12.34 USD"),
        (Money(100000000), "1000000.00 USD"),
        (Money(5, "EUR"), "0.05 EUR"),
    ],
)
def test_str(m, s):
    assert str(m) == s


@pytest.mark.parametrize("s", ["12.34", "-0.5", "7", "0", "-0.01", "999.99"])
def test_str_parse_roundtrip(s):
    m = Money.parse(s, "CAD")
    amount, cur = str(m).split(" ")
    assert cur == "CAD"
    assert Money.parse(amount, cur) == m


# ---------- value semantics ----------

def test_default_currency_and_equality():
    assert Money(5) == Money(5, "USD")
    assert Money(5, "USD") != Money(5, "EUR")
    assert hash(Money(5)) == hash(Money(5, "USD"))


def test_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Money(1).cents = 2


@pytest.mark.xfail(strict=True, reason="known bug: remainder cents can go to zero-ratio parts")
def test_allocate_zero_ratio_never_receives_remainder():
    assert cents(Money(101).allocate([0, 1, 1])) == [0, 51, 50]
