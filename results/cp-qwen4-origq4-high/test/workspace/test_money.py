"""Tests for money.Money: parse, add, allocate, __str__."""
import pytest

from money import Money


# ---------------------------------------------------------------------------
# parse
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text, expected_cents",
    [
        ("12.34", 1234),
        ("7", 700),
        ("0", 0),
        ("0.00", 0),
        ("0.01", 1),
        ("12.3", 1230),  # single decimal padded to 2 places
        ("12.04", 1204),
        ("007.5", 750),  # leading zeros allowed
        ("-0.5", -50),
        ("-12.34", -1234),
        ("-0", 0),  # negative zero collapses to 0
        ("-0.00", 0),
        ("  12.34  ", 1234),  # surrounding whitespace stripped
        ("123456789012.34", 12345678901234),  # large values stay exact
    ],
)
def test_parse_valid(text, expected_cents):
    assert Money.parse(text).cents == expected_cents


@pytest.mark.parametrize("text", [
    "",            # empty
    "abc",
    "1.234",       # three decimals
    ".5",          # missing whole part
    "5.",          # trailing dot
    "+5",          # plus sign not allowed
    "--5",
    "1,000.00",    # thousands separator
    "1 2",
    "1.2.3",
    "  ",
    "12e3",
])
def test_parse_invalid_raises(text):
    with pytest.raises(ValueError, match="bad amount"):
        Money.parse(text)


def test_parse_default_currency():
    assert Money.parse("1.00").currency == "USD"


def test_parse_custom_currency():
    m = Money.parse("1.00", currency="EUR")
    assert m.cents == 100
    assert m.currency == "EUR"


# ---------------------------------------------------------------------------
# add
# ---------------------------------------------------------------------------

def test_add_same_currency():
    assert Money(100) + Money(250) == Money(350)


def test_add_negatives():
    assert Money(-100) + Money(250) == Money(150)
    assert Money(-100) + Money(-250) == Money(-350)


def test_add_zero():
    assert Money(0, "EUR") + Money(0, "EUR") == Money(0, "EUR")


def test_add_preserves_currency():
    assert (Money(1, "GBP") + Money(2, "GBP")).currency == "GBP"


def test_add_is_pure():
    a, b = Money(100), Money(200)
    _ = a + b
    assert a.cents == 100 and b.cents == 200  # operands unchanged


def test_add_currency_mismatch_raises():
    with pytest.raises(ValueError, match="currency mismatch"):
        Money(100, "USD") + Money(100, "EUR")


# ---------------------------------------------------------------------------
# allocate
# ---------------------------------------------------------------------------

def test_allocate_even_split():
    parts = Money(100).allocate([1, 1])
    assert parts == [Money(50), Money(50)]


def test_allocate_uneven_ratios():
    parts = Money(100).allocate([1, 3])
    assert parts == [Money(25), Money(75)]


def test_allocate_remainders_go_to_earliest_parts():
    # 100 cents split 2 ways: 50/50 exactly; use 5 cents -> one part gets extra
    parts = Money(5).allocate([1, 1])
    assert parts == [Money(3), Money(2)]
    assert sum(p.cents for p in parts) == 5


def test_allocate_remainder_wrapping_not_needed_but_total_exact():
    for cents in range(0, 50):
        for ratios in ([1, 1], [1, 2], [3, 1, 1], [1, 0, 2]):
            parts = Money(cents).allocate(ratios)
            assert sum(p.cents for p in parts) == cents
            assert len(parts) == len(ratios)


def test_allocate_single_ratio():
    assert Money(1234).allocate([1]) == [Money(1234)]
    assert Money(1234).allocate([7]) == [Money(1234)]  # ratios are relative


def test_allocate_zero_ratios_allowed():
    assert Money(100).allocate([2, 0]) == [Money(100), Money(0)]
    assert Money(100).allocate([0, 3]) == [Money(0), Money(100)]


def test_allocate_negative_amount():
    parts = Money(-5).allocate([1, 1])
    assert sum(p.cents for p in parts) == -5
    assert all(isinstance(p, Money) for p in parts)


def test_allocate_preserves_currency():
    parts = Money(100, "EUR").allocate([1, 1])
    assert all(p.currency == "EUR" for p in parts)


@pytest.mark.parametrize("ratios", [
    [],            # empty
    [0, 0],        # all zero
    [0, 0, 0],
    [1, -1],       # negative ratio
    [-5],          # negative single ratio
    [1, -0.5],     # negative (float) ratio
])
def test_allocate_bad_ratios_raise(ratios):
    with pytest.raises(ValueError, match="bad ratios"):
        Money(100).allocate(ratios)


# ---------------------------------------------------------------------------
# __str__
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "cents, expected",
    [
        (1234, "12.34 USD"),
        (0, "0.00 USD"),
        (5, "0.05 USD"),
        (50, "0.50 USD"),
        (100, "1.00 USD"),
        (99, "0.99 USD"),
        (-1, "-0.01 USD"),
        (-50, "-0.50 USD"),
        (-1234, "-12.34 USD"),
        (123456789, "1234567.89 USD"),
    ],
)
def test_str_formatting(cents, expected):
    assert str(Money(cents)) == expected


def test_str_custom_currency():
    assert str(Money(-150, "EUR")) == "-1.50 EUR"


def test_str_roundtrip_with_parse():
    # str normalizes to exactly 2 decimals
    assert str(Money.parse("12.34")) == "12.34 USD"
    assert str(Money.parse("7")) == "7.00 USD"
    assert str(Money.parse("-0.5")) == "-0.50 USD"
    assert str(Money.parse("0.01")) == "0.01 USD"