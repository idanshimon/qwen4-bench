import dataclasses
import itertools

import pytest

from money import Money


# --------------------------------------------------------------------------- construction

def test_default_currency_is_usd():
    assert Money(5).currency == "USD"


def test_is_frozen():
    m = Money(100)
    with pytest.raises(dataclasses.FrozenInstanceError):
        m.cents = 5


def test_equality_and_hash_by_value():
    assert Money(100, "EUR") == Money(100, "EUR")
    assert Money(100, "EUR") != Money(100, "USD")
    assert Money(100) != Money(101)
    assert len({Money(1), Money(1), Money(1, "EUR")}) == 2


# --------------------------------------------------------------------------- parse

@pytest.mark.parametrize(
    "text, cents",
    [
        ("12.34", 1234),
        ("-0.5", -50),
        ("7", 700),
        ("0", 0),
        ("0.00", 0),
        ("-0", 0),
        ("-0.00", 0),
        ("0.01", 1),
        ("-0.01", -1),
        ("0.1", 10),
        ("1.05", 105),
        ("1.50", 150),
        ("-12.34", -1234),
        ("007.5", 750),
        ("100", 10000),
        ("99999999999999999999.99", 9999999999999999999999),  # exact, no float rounding
    ],
)
def test_parse_valid(text, cents):
    assert Money.parse(text) == Money(cents, "USD")


def test_parse_single_fraction_digit_is_tens_of_cents():
    assert Money.parse("0.5").cents == 50
    assert Money.parse("0.05").cents == 5


def test_parse_negative_zero_is_plain_zero():
    assert Money.parse("-0.00").cents == 0
    assert str(Money.parse("-0")) == "0.00 USD"


@pytest.mark.parametrize(
    "text, cents", [("  12.34", 1234), ("12.34  ", 1234), ("\t12.34\n", 1234), (" -1.5 ", -150)]
)
def test_parse_strips_surrounding_whitespace(text, cents):
    assert Money.parse(text).cents == cents


def test_parse_currency_argument():
    m = Money.parse("3.10", "EUR")
    assert m == Money(310, "EUR")
    assert Money.parse("1", currency="JPY").currency == "JPY"


@pytest.mark.parametrize(
    "text",
    [
        "12.345",   # more than 2 decimals
        "0.001",
        "1.000",
        "",
        "   ",
        "abc",
        "1.",       # dangling point
        ".5",       # missing whole part
        "+5",       # explicit plus not allowed
        "--5",
        "- 5",      # space between sign and digits
        "5-",
        "1,000",
        "1 000",
        "1.2.3",
        "1e3",
        "$5",
        "5 USD",
        "0x10",
        "1.-5",
        "nan",
        "inf",
    ],
)
def test_parse_invalid_raises_value_error(text):
    with pytest.raises(ValueError, match="bad amount"):
        Money.parse(text)


def test_parse_error_message_includes_input():
    with pytest.raises(ValueError, match=r"'12\.345'"):
        Money.parse("12.345")


@pytest.mark.xfail(
    strict=True,
    reason="BUG: regex \\d matches non-ASCII Unicode digits, so e.g. Arabic-Indic "
    "'١٢' parses as 12.00",
)
@pytest.mark.parametrize("text", ["١٢", "１２.３４"])
def test_parse_rejects_non_ascii_digits(text):
    with pytest.raises(ValueError):
        Money.parse(text)


# --------------------------------------------------------------------------- __add__

def test_add_same_currency():
    assert Money(150) + Money(275) == Money(425)


def test_add_preserves_currency():
    result = Money(100, "EUR") + Money(1, "EUR")
    assert result == Money(101, "EUR")
    assert result.currency == "EUR"


def test_add_negative_and_zero():
    assert Money(100) + Money(-250) == Money(-150)
    assert Money(-5) + Money(5) == Money(0)
    assert Money(42) + Money(0) == Money(42)


def test_add_is_commutative_and_associative():
    a, b, c = Money(1), Money(-20), Money(333)
    assert a + b == b + a
    assert (a + b) + c == a + (b + c)


def test_add_does_not_mutate_operands():
    a, b = Money(1), Money(2)
    a + b
    assert a == Money(1) and b == Money(2)


def test_add_is_exact_where_floats_are_not():
    assert Money.parse("0.1") + Money.parse("0.2") == Money.parse("0.3")


def test_add_currency_mismatch_raises():
    with pytest.raises(ValueError, match="currency mismatch"):
        Money(100, "USD") + Money(100, "EUR")


def test_add_currency_comparison_is_case_sensitive():
    with pytest.raises(ValueError, match="currency mismatch"):
        Money(1, "usd") + Money(1, "USD")


# --------------------------------------------------------------------------- allocate

@pytest.mark.parametrize(
    "cents, ratios, expected",
    [
        (100, [1, 1], [50, 50]),
        (100, [1, 1, 1], [34, 33, 33]),
        (5, [1, 1, 1], [2, 2, 1]),
        (100, [3, 7], [30, 70]),
        (100, [70, 20, 10], [70, 20, 10]),
        (5, [3, 7], [2, 3]),          # 1.5 -> 1 (+1 rem), 3.5 -> 3
        (1, [1, 1, 1], [1, 0, 0]),
        (2, [1, 1, 1], [1, 1, 0]),
        (0, [1, 2, 3], [0, 0, 0]),
        (1000, [1], [1000]),
        (7, [5], [7]),
        (100, [2, 2], [50, 50]),      # ratios need not be normalized
        (10, [1, 0, 1], [5, 0, 5]),   # zero ratio, no remainder
    ],
)
def test_allocate_values(cents, ratios, expected):
    parts = Money(cents).allocate(ratios)
    assert [p.cents for p in parts] == expected


def test_allocate_remainder_goes_to_earliest_parts_one_cent_each():
    parts = [p.cents for p in Money(11).allocate([1, 1, 1, 1])]
    assert parts == [3, 3, 3, 2]
    assert max(parts) - min(parts) <= 1


def test_allocate_preserves_currency_and_returns_money():
    parts = Money(1001, "EUR").allocate([1, 2])
    assert all(isinstance(p, Money) and p.currency == "EUR" for p in parts)


def test_allocate_returns_one_part_per_ratio():
    assert len(Money(100).allocate([1, 0, 4, 9, 2])) == 5


def test_allocate_does_not_mutate_inputs():
    m, ratios = Money(100), [1, 2]
    m.allocate(ratios)
    assert m == Money(100) and ratios == [1, 2]


def test_allocate_negative_amount():
    parts = [p.cents for p in Money(-100).allocate([1, 1, 1])]
    assert sum(parts) == -100
    assert sorted(parts) == [-34, -33, -33]
    assert max(parts) - min(parts) <= 1


@pytest.mark.parametrize(
    "cents", [0, 1, 2, 7, 99, 100, 101, 12345, -1, -7, -100, -12345, 10**20 + 3]
)
@pytest.mark.parametrize(
    "ratios",
    [[1], [1, 1], [1, 1, 1], [1, 2, 3], [3, 7], [0, 1], [1, 0, 1], [5, 0, 0, 2], [1] * 7,
     [10**9, 1]],
)
def test_allocate_total_always_equals_original(cents, ratios):
    original = Money(cents, "GBP")
    parts = original.allocate(ratios)
    total = parts[0]
    for p in parts[1:]:
        total = total + p
    assert total == original


def test_allocate_total_exhaustive_small_cases():
    for cents in range(-30, 31):
        for ratios in itertools.product(range(4), repeat=3):
            if sum(ratios) == 0:
                continue
            parts = Money(cents).allocate(list(ratios))
            assert sum(p.cents for p in parts) == cents, (cents, ratios)


@pytest.mark.parametrize("ratios", [[], [0], [0, 0, 0]])
def test_allocate_empty_or_all_zero_ratios_raise(ratios):
    with pytest.raises(ValueError, match="bad ratios"):
        Money(100).allocate(ratios)


@pytest.mark.parametrize("ratios", [[-1], [1, -1], [2, -1], [-1, -1], [3, 0, -1]])
def test_allocate_negative_ratios_raise(ratios):
    with pytest.raises(ValueError, match="bad ratios"):
        Money(100).allocate(ratios)


@pytest.mark.xfail(
    strict=True,
    reason="BUG: remainder cents are handed out by position without regard to ratio, "
    "so a part with ratio 0 can receive money (Money(5).allocate([0,1,1]) -> [1,2,2])",
)
@pytest.mark.parametrize("cents", [5, -5, 1])
def test_allocate_zero_ratio_part_gets_nothing(cents):
    parts = Money(cents).allocate([0, 1, 1])
    assert parts[0].cents == 0
    assert sum(p.cents for p in parts) == cents


# --------------------------------------------------------------------------- __str__

@pytest.mark.parametrize(
    "money, text",
    [
        (Money(1234), "12.34 USD"),
        (Money(0), "0.00 USD"),
        (Money(1), "0.01 USD"),
        (Money(10), "0.10 USD"),
        (Money(5), "0.05 USD"),
        (Money(100), "1.00 USD"),
        (Money(700), "7.00 USD"),
        (Money(-50), "-0.50 USD"),
        (Money(-1), "-0.01 USD"),
        (Money(-1234), "-12.34 USD"),
        (Money(123456789), "1234567.89 USD"),  # no thousands separators
        (Money(250, "EUR"), "2.50 EUR"),
    ],
)
def test_str(money, text):
    assert str(money) == text


@pytest.mark.parametrize(
    "text", ["12.34", "-0.5", "7", "0", "0.01", "-0.01", "-99.9", "123456789.01"]
)
def test_str_round_trips_through_parse(text):
    m = Money.parse(text, "CHF")
    amount, currency = str(m).split(" ")
    assert currency == "CHF"
    assert Money.parse(amount, currency) == m
