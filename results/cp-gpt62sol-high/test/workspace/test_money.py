import pytest

from money import Money


@pytest.mark.parametrize(
    ("amount", "cents"),
    [
        ("12.34", 1234),
        ("-0.5", -50),
        ("7", 700),
        ("-7", -700),
        ("3.4", 340),
        ("0.01", 1),
        ("-12.34", -1234),
        (" \t001.02\n", 102),
        ("0", 0),
        ("-0.00", 0),
        ("90071992547409.93", 9_007_199_254_740_993),
    ],
)
def test_parse_amount_as_exact_cents(amount, cents):
    assert Money.parse(amount) == Money(cents, "USD")


def test_parse_preserves_explicit_currency():
    assert Money.parse("1.25", currency="EUR") == Money(125, "EUR")


@pytest.mark.parametrize(
    "amount",
    [
        "1.234",
        "1.000",
        "-0.001",
        "",
        " \t\n",
        ".50",
        "1.",
        "+1",
        "--1",
        "- 1",
        "1 2",
        "1.2.3",
        "1,000.00",
        "$1.00",
        "1.00 USD",
        "1e2",
        "NaN",
    ],
)
def test_parse_rejects_invalid_amounts(amount):
    with pytest.raises(ValueError):
        Money.parse(amount)


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        (99, 2, 101),
        (-125, 50, -75),
        (-125, -50, -175),
        (125, -125, 0),
        (0, 125, 125),
        (9_007_199_254_740_992, 1, 9_007_199_254_740_993),
    ],
)
def test_add_combines_cents_and_preserves_currency(left, right, expected):
    assert Money(left, "EUR") + Money(right, "EUR") == Money(expected, "EUR")


def test_add_rejects_different_currencies_even_for_zero():
    with pytest.raises(ValueError, match="currency mismatch"):
        Money(125, "USD") + Money(0, "EUR")


@pytest.mark.parametrize(
    ("cents", "ratios", "expected"),
    [
        (120, [1, 2, 3], [20, 40, 60]),
        (7, [4], [7]),
        (5, [1, 1, 1], [2, 2, 1]),
        (10, [3, 2, 1], [6, 3, 1]),  # Order, not largest fractional share.
        (2, [1, 1, 1, 1], [1, 1, 0, 0]),
        (5, [0, 1, 1], [1, 2, 2]),  # The earliest part gets the extra cent.
        (8, [1, 0, 3], [2, 0, 6]),
        (0, [1, 2, 3], [0, 0, 0]),
        (-10, [1, 1, 1], [-3, -3, -4]),
        (-1, [1, 1, 1], [0, 0, -1]),
        (
            9_007_199_254_740_993,
            [1, 1],
            [4_503_599_627_370_497, 4_503_599_627_370_496],
        ),
    ],
)
def test_allocate_splits_cents_in_order_and_preserves_total(cents, ratios, expected):
    amount = Money(cents, "EUR")

    parts = amount.allocate(ratios)

    assert parts == [Money(part, "EUR") for part in expected]
    assert sum(part.cents for part in parts) == amount.cents


@pytest.mark.parametrize("ratios", [[], [0], [0, 0], [-1], [1, -1], [3, -1]])
def test_allocate_rejects_invalid_ratios(ratios):
    with pytest.raises(ValueError):
        Money(100).allocate(ratios)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (Money(0), "0.00 USD"),
        (Money(1), "0.01 USD"),
        (Money(105), "1.05 USD"),
        (Money(100), "1.00 USD"),
        (Money(150), "1.50 USD"),
        (Money(-1), "-0.01 USD"),
        (Money(-100), "-1.00 USD"),
        (Money(-123456, "EUR"), "-1234.56 EUR"),
        (Money(9_007_199_254_740_993), "90071992547409.93 USD"),
    ],
)
def test_str_formats_cents_and_currency(amount, expected):
    assert str(amount) == expected
