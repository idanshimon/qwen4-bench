import pytest

from money import Money


@pytest.mark.parametrize(
    ("amount", "expected_cents"),
    [
        ("12.34", 1234),
        ("-0.5", -50),
        ("7", 700),
        ("0.01", 1),
        ("-0.01", -1),
        ("-7", -700),
        ("0", 0),
        ("-0.00", 0),
        ("0007.05", 705),
        (" \t12.30\n", 1230),
        ("90071992547409.93", 9_007_199_254_740_993),
    ],
)
def test_parse_returns_exact_cents_in_default_currency(amount, expected_cents):
    assert Money.parse(amount) == Money(expected_cents, "USD")


def test_parse_preserves_explicit_currency():
    assert Money.parse("7.2", currency="EUR") == Money(720, "EUR")


@pytest.mark.parametrize(
    "amount",
    [
        "",
        " \t\n",
        "hello",
        "12.345",
        "1.000",
        "-0.001",
        ".50",
        "7.",
        "+7",
        "-",
        "--7",
        "- 7",
        "1 2",
        "1.2.3",
        "1,000.00",
        "1e2",
        "12.34 USD",
    ],
)
def test_parse_rejects_invalid_amounts(amount):
    with pytest.raises(ValueError):
        Money.parse(amount)


@pytest.mark.parametrize(
    ("left_cents", "right_cents", "currency", "expected_cents"),
    [
        (125, 75, "USD", 200),
        (30, -80, "USD", -50),
        (-25, -75, "EUR", -100),
        (-50, 50, "EUR", 0),
        (0, 37, "JPY", 37),
        (9_007_199_254_740_992, 1, "USD", 9_007_199_254_740_993),
    ],
)
def test_add_sums_cents_and_preserves_currency(
    left_cents, right_cents, currency, expected_cents
):
    assert Money(left_cents, currency) + Money(right_cents, currency) == Money(
        expected_cents, currency
    )


@pytest.mark.parametrize(("left_cents", "right_cents"), [(100, 200), (0, 0)])
def test_add_rejects_mismatched_currencies(left_cents, right_cents):
    with pytest.raises(ValueError):
        Money(left_cents, "USD") + Money(right_cents, "EUR")


@pytest.mark.parametrize(
    ("cents", "ratios", "expected_cents"),
    [
        pytest.param(120, [1, 2, 3], [20, 40, 60], id="exact-weighted-split"),
        pytest.param(10, [1, 2, 4], [2, 3, 5], id="remainder-by-position"),
        pytest.param(10, [1, 1, 1], [4, 3, 3], id="one-remainder-cent"),
        pytest.param(2, [1, 1, 1, 1], [1, 1, 0, 0], id="fewer-cents-than-parts"),
        pytest.param(9, [7], [9], id="single-part"),
        pytest.param(20, [0, 2, 0], [0, 20, 0], id="zero-ratios-allowed"),
        pytest.param(5, [0, 1, 1], [1, 2, 2], id="remainder-includes-first-part"),
        pytest.param(0, [2, 0, 1], [0, 0, 0], id="zero-amount"),
        pytest.param(-10, [1, 1, 1], [-3, -3, -4], id="negative-amount"),
    ],
)
def test_allocate_splits_in_ratio_order_and_preserves_total(cents, ratios, expected_cents):
    amount = Money(cents, "EUR")
    parts = amount.allocate(ratios)

    assert parts == [Money(part_cents, "EUR") for part_cents in expected_cents]
    assert sum(part.cents for part in parts) == amount.cents


@pytest.mark.parametrize(
    "ratios",
    [
        pytest.param([], id="empty"),
        pytest.param([0], id="single-zero"),
        pytest.param([0, 0, 0], id="all-zero"),
        pytest.param([-1], id="negative-total"),
        pytest.param([1, -1], id="zero-total-with-negative"),
        pytest.param([2, -1], id="positive-total-with-negative"),
    ],
)
def test_allocate_rejects_invalid_ratios(ratios):
    with pytest.raises(ValueError):
        Money(100).allocate(ratios)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (Money(1234), "12.34 USD"),
        (Money(1205), "12.05 USD"),
        (Money(1200), "12.00 USD"),
        (Money(5), "0.05 USD"),
        (Money(0), "0.00 USD"),
        (Money(-5), "-0.05 USD"),
        (Money(-1200, "EUR"), "-12.00 EUR"),
        (Money(1050, "JPY"), "10.50 JPY"),
    ],
)
def test_str_formats_sign_two_decimal_places_and_currency(amount, expected):
    assert str(amount) == expected
