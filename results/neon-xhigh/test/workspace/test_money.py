"""Tests for money.Money."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pytest

from money import Money


class TestMoneyBasics:
    def test_default_currency_is_usd(self) -> None:
        m = Money(1234)
        assert m.cents == 1234
        assert m.currency == "USD"

    def test_custom_currency(self) -> None:
        m = Money(500, "EUR")
        assert m.cents == 500
        assert m.currency == "EUR"

    def test_equality(self) -> None:
        assert Money(100, "USD") == Money(100)
        assert Money(100, "USD") != Money(200, "USD")
        assert Money(100, "USD") != Money(100, "EUR")

    def test_immutability(self) -> None:
        m = Money(100, "USD")
        with pytest.raises(FrozenInstanceError):
            m.cents = 200  # type: ignore[misc]
        with pytest.raises(FrozenInstanceError):
            m.currency = "EUR"  # type: ignore[misc]

    def test_hashable(self) -> None:
        items = {Money(100, "USD"), Money(100, "USD"), Money(100, "EUR")}
        assert len(items) == 2


class TestParse:
    @pytest.mark.parametrize(
        ("text", "expected_cents"),
        [
            # Documented examples
            ("12.34", 1234),
            ("-0.5", -50),
            ("7", 700),
            # Whole numbers
            ("0", 0),
            ("-0", 0),
            ("-7", -700),
            ("100", 10000),
            ("007", 700),
            # One decimal place
            ("0.0", 0),
            ("-0.0", 0),
            ("0.5", 50),
            ("12.3", 1230),
            ("-12.3", -1230),
            # Two decimal places
            ("0.00", 0),
            ("-0.00", 0),
            ("0.01", 1),
            ("-0.01", -1),
            ("0.05", 5),
            ("-0.05", -5),
            ("1.20", 120),
            ("12.05", 1205),
            ("-1.25", -125),
            ("-12.34", -1234),
            ("00.05", 5),
            ("-00.05", -5),
            # Surrounding whitespace
            ("  12.34  ", 1234),
            ("\t-0.5\n", -50),
            (" 7 ", 700),
            # Large exact amount (beyond float64 precision)
            ("1000000000000000.99", 100000000000000099),
            ("-1000000000000000.99", -100000000000000099),
        ],
    )
    def test_parse_valid_amounts(self, text: str, expected_cents: int) -> None:
        result = Money.parse(text)
        assert result == Money(expected_cents, "USD")

    def test_parse_custom_currency(self) -> None:
        assert Money.parse("12.34", "EUR") == Money(1234, "EUR")
        assert Money.parse("-0.5", currency="GBP") == Money(-50, "GBP")

    @pytest.mark.parametrize(
        "bad_text",
        [
            # Too many decimal places
            "1.234",
            "0.001",
            "1.000",
            "-1.234",
            "12.3456",
            # Empty / whitespace only
            "",
            "   ",
            "\t\n",
            # Missing whole or fractional digits around decimal point
            ".5",
            ".50",
            "-.5",
            "5.",
            "-5.",
            "0.",
            ".",
            # Invalid sign usage
            "+5",
            "+1.23",
            "--5",
            "5-",
            "-",
            "- 5",
            # Non-dot separators, internal spaces, multiple dots
            "12,34",
            "1,000.00",
            "12a34",
            "1.2.3",
            "12 .34",
            "12. 34",
            "1 2.34",
            # Extra characters, currency symbols, non-numeric, scientific notation
            "$12.34",
            "12.34 USD",
            "12.34abc",
            "abc12.34",
            "abc",
            "1e2",
            "1e-2",
            "NaN",
            "inf",
        ],
    )
    def test_parse_invalid_amounts_raise_value_error(self, bad_text: str) -> None:
        with pytest.raises(ValueError, match="bad amount"):
            Money.parse(bad_text)


class TestAdd:
    def test_add_positive_amounts(self) -> None:
        assert Money(100) + Money(250) == Money(350)

    def test_add_exact_decimal_no_float_drift(self) -> None:
        assert Money.parse("0.1") + Money.parse("0.2") == Money.parse("0.3")

    def test_add_zero(self) -> None:
        m = Money(123)
        assert m + Money(0) == m
        assert Money(0) + m == m
        assert Money(0) + Money(0) == Money(0)

    def test_add_negative_amounts(self) -> None:
        assert Money(500) + Money(-200) == Money(300)
        assert Money(500) + Money(-500) == Money(0)
        assert Money(200) + Money(-500) == Money(-300)
        assert Money(-100) + Money(-250) == Money(-350)

    def test_add_preserves_non_default_currency(self) -> None:
        assert Money(100, "EUR") + Money(50, "EUR") == Money(150, "EUR")

    def test_add_commutative_and_associative(self) -> None:
        a, b, c = Money(123), Money(-45), Money(678)
        assert a + b == b + a
        assert (a + b) + c == a + (b + c)

    def test_add_currency_mismatch_raises(self) -> None:
        with pytest.raises(ValueError, match="currency mismatch"):
            _ = Money(100, "USD") + Money(100, "EUR")

    def test_add_currency_mismatch_even_for_zero_amounts(self) -> None:
        with pytest.raises(ValueError, match="currency mismatch"):
            _ = Money(0, "USD") + Money(0, "EUR")

    def test_add_currency_mismatch_case_sensitive(self) -> None:
        with pytest.raises(ValueError, match="currency mismatch"):
            _ = Money(100, "USD") + Money(100, "usd")


class TestAllocate:
    @pytest.mark.parametrize(
        ("cents", "ratios", "expected"),
        [
            # Even splits (no remainder)
            (100, [1, 1], [50, 50]),
            (300, [1, 2], [100, 200]),
            (100, [1, 1, 1, 1], [25, 25, 25, 25]),
            (100, [10, 20, 70], [10, 20, 70]),
            # Remainders distributed one cent at a time to earliest parts
            (100, [1, 1, 1], [34, 33, 33]),
            (101, [1, 1, 1], [34, 34, 33]),
            (100, [1, 1, 1, 1, 1, 1], [17, 17, 17, 17, 16, 16]),
            (1, [1, 1, 1], [1, 0, 0]),
            (2, [1, 1, 1], [1, 1, 0]),
            (5, [1, 1, 1], [2, 2, 1]),
            # Unequal ratios with remainders
            (5, [3, 7], [2, 3]),
            (3, [1, 4], [1, 2]),
            (10, [1, 6], [2, 8]),
            (10, [1, 2, 3], [2, 3, 5]),
            (100, [1, 3, 5], [12, 33, 55]),
            # Single ratio
            (123, [1], [123]),
            (123, [5], [123]),
            # Scaled ratios
            (100, [2, 2, 2], [34, 33, 33]),
            # Zero ratios alongside positive ratios
            (100, [0, 1], [0, 100]),
            (100, [1, 0], [100, 0]),
            (100, [0, 1, 1], [0, 50, 50]),
            (100, [1, 0, 3], [25, 0, 75]),
            # Zero amount
            (0, [1, 2, 3], [0, 0, 0]),
            # Negative amounts
            (-100, [1, 1], [-50, -50]),
            (-100, [1, 1, 1], [-33, -33, -34]),
            (-101, [1, 1, 1], [-33, -34, -34]),
            (-1, [1, 1, 1], [0, 0, -1]),
            (-100, [1, 2], [-33, -67]),
            # Large exact integer amounts (beyond float64 precision)
            (10**18 + 1, [1, 1], [5 * 10**17 + 1, 5 * 10**17]),
        ],
    )
    def test_allocate_splits(
        self, cents: int, ratios: list[int], expected: list[int]
    ) -> None:
        result = Money(cents).allocate(ratios)
        assert result == [Money(p) for p in expected]

    def test_allocate_preserves_currency(self) -> None:
        parts = Money(100, "EUR").allocate([1, 1, 1])
        assert parts == [Money(34, "EUR"), Money(33, "EUR"), Money(33, "EUR")]

    def test_allocate_does_not_mutate_ratios(self) -> None:
        ratios = [1, 2, 3]
        Money(100).allocate(ratios)
        assert ratios == [1, 2, 3]

    @pytest.mark.parametrize("cents", [-101, -100, -7, -1, 0, 1, 7, 100, 101, 9999])
    @pytest.mark.parametrize(
        "ratios",
        [[1], [1, 1], [1, 1, 1], [1, 2, 3], [3, 7], [0, 2, 5], [1, 1, 1, 1, 1, 1, 1]],
    )
    def test_allocate_total_always_equals_self(
        self, cents: int, ratios: list[int]
    ) -> None:
        m = Money(cents, "GBP")
        parts = m.allocate(ratios)
        assert len(parts) == len(ratios)
        assert all(p.currency == "GBP" for p in parts)
        assert sum(parts, Money(0, "GBP")) == m

    @pytest.mark.parametrize(
        "bad_ratios",
        [
            [],
            [0],
            [0, 0, 0],
            [-1],
            [-1, -2],
            [-1, 3],
            [5, -1],
            [-1, 1],
            [0, -1, 5],
        ],
    )
    def test_allocate_bad_ratios_raise_value_error(
        self, bad_ratios: list[int]
    ) -> None:
        with pytest.raises(ValueError, match="bad ratios"):
            Money(100).allocate(bad_ratios)

    def test_allocate_zero_money_with_all_zero_ratios_raises(self) -> None:
        with pytest.raises(ValueError, match="bad ratios"):
            Money(0).allocate([0, 0])


class TestStr:
    @pytest.mark.parametrize(
        ("money", "expected"),
        [
            (Money(0), "0.00 USD"),
            (Money(1), "0.01 USD"),
            (Money(5), "0.05 USD"),
            (Money(10), "0.10 USD"),
            (Money(50), "0.50 USD"),
            (Money(99), "0.99 USD"),
            (Money(100), "1.00 USD"),
            (Money(105), "1.05 USD"),
            (Money(120), "1.20 USD"),
            (Money(700), "7.00 USD"),
            (Money(1234), "12.34 USD"),
            (Money(123456789), "1234567.89 USD"),
            # Negative amounts (including sub-dollar amounts)
            (Money(-1), "-0.01 USD"),
            (Money(-5), "-0.05 USD"),
            (Money(-50), "-0.50 USD"),
            (Money(-99), "-0.99 USD"),
            (Money(-100), "-1.00 USD"),
            (Money(-105), "-1.05 USD"),
            (Money(-1234), "-12.34 USD"),
            (Money(-123456789), "-1234567.89 USD"),
            # Non-default currencies
            (Money(1234, "EUR"), "12.34 EUR"),
            (Money(-50, "GBP"), "-0.50 GBP"),
            (Money(0, "JPY"), "0.00 JPY"),
        ],
    )
    def test_str_formatting(self, money: Money, expected: str) -> None:
        assert str(money) == expected

    @pytest.mark.parametrize(
        ("cents", "currency"),
        [
            (0, "USD"),
            (1, "USD"),
            (-1, "USD"),
            (50, "EUR"),
            (-50, "EUR"),
            (105, "GBP"),
            (-105, "GBP"),
            (1234567, "CAD"),
            (-1234567, "CAD"),
        ],
    )
    def test_str_round_trips_with_parse(self, cents: int, currency: str) -> None:
        original = Money(cents, currency)
        amount_str, cur = str(original).split(" ")
        assert cur == currency
        assert Money.parse(amount_str, cur) == original
