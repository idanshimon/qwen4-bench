"""Comprehensive pytest suite for money.Money."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from functools import reduce
import operator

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

    def test_immutability(self) -> None:
        m = Money(100, "USD")
        with pytest.raises(FrozenInstanceError):
            m.cents = 200  # type: ignore[misc]
        with pytest.raises(FrozenInstanceError):
            m.currency = "EUR"  # type: ignore[misc]

    def test_equality_and_hashing(self) -> None:
        a = Money(100, "USD")
        b = Money(100, "USD")
        c = Money(100, "EUR")
        d = Money(200, "USD")

        assert a == b
        assert a != c
        assert a != d
        assert hash(a) == hash(b)
        assert len({a, b, c, d}) == 3


class TestMoneyParse:
    @pytest.mark.parametrize(
        ("text", "expected_cents"),
        [
            # Docstring examples
            ("12.34", 1234),
            ("-0.5", -50),
            ("7", 700),
            # Positive values with 0, 1, or 2 decimals
            ("0", 0),
            ("0.0", 0),
            ("0.00", 0),
            ("0.01", 1),
            ("0.09", 9),
            ("0.1", 10),
            ("0.5", 50),
            ("0.99", 99),
            ("1.00", 100),
            ("12.3", 1230),
            ("100.00", 10000),
            ("1000000", 100_000_000),
            # Negative values
            ("-0", 0),
            ("-0.0", 0),
            ("-0.00", 0),
            ("-0.01", -1),
            ("-0.05", -5),
            ("-0.99", -99),
            ("-1", -100),
            ("-1.2", -120),
            ("-7", -700),
            ("-12.34", -1234),
            # Leading zeros
            ("007", 700),
            ("00.05", 5),
            ("-00.50", -50),
            # Surrounding whitespace is stripped
            ("  12.34  ", 1234),
            ("\t-0.5\n", -50),
            (" 7 ", 700),
            # Float-precision sensitive and very large exact values
            ("0.10", 10),
            ("0.20", 20),
            ("1.15", 115),
            ("19.99", 1999),
            ("99999999999999999.99", 9_999_999_999_999_999_999),
            ("-99999999999999999.99", -9_999_999_999_999_999_999),
        ],
    )
    def test_parse_valid_amounts(self, text: str, expected_cents: int) -> None:
        result = Money.parse(text)
        assert result == Money(expected_cents, "USD")

    def test_parse_custom_currency_positional_and_keyword(self) -> None:
        assert Money.parse("12.34", "EUR") == Money(1234, "EUR")
        assert Money.parse("-0.5", currency="GBP") == Money(-50, "GBP")

    @pytest.mark.parametrize(
        "bad_input",
        [
            # Too many decimal places
            "1.234",
            "0.001",
            "1.000",
            "-1.234",
            "12.3456",
            # Empty or whitespace only
            "",
            " ",
            "   ",
            "\t\n",
            # Missing whole or fractional digits around decimal point
            ".5",
            ".50",
            "-.5",
            "12.",
            "-12.",
            ".",
            "-.",
            # Invalid sign usage
            "+12.34",
            "+5",
            "+0",
            "--12.34",
            "-",
            "- 5",
            "12.34-",
            # Currency symbols / labels
            "$12.34",
            "-$12.34",
            "12.34 USD",
            # Grouping separators / multiple decimal points
            "1,234.56",
            "1_000.00",
            "1.2.3",
            "12..34",
            # Non-numeric / scientific notation / special float strings
            "abc",
            "12a.34",
            "12.3a",
            "1e2",
            "1e-2",
            "NaN",
            "inf",
            "-inf",
            # Internal whitespace or newlines
            "12 34",
            "12. 34",
            "12 .34",
            "12.34\n56",
        ],
    )
    def test_parse_invalid_amounts_raise_value_error(self, bad_input: str) -> None:
        with pytest.raises(ValueError, match="bad amount"):
            Money.parse(bad_input)


class TestMoneyAdd:
    @pytest.mark.parametrize(
        ("a", "b", "expected"),
        [
            (Money(100), Money(250), Money(350)),
            (Money(100, "EUR"), Money(250, "EUR"), Money(350, "EUR")),
            # Zero identity
            (Money(1234), Money(0), Money(1234)),
            (Money(0), Money(1234), Money(1234)),
            (Money(0, "GBP"), Money(0, "GBP"), Money(0, "GBP")),
            # Negative amounts
            (Money(500), Money(-200), Money(300)),
            (Money(500), Money(-500), Money(0)),
            (Money(200), Money(-500), Money(-300)),
            (Money(-200), Money(-300), Money(-500)),
            # Large exact amounts
            (Money(10**18), Money(1), Money(10**18 + 1)),
        ],
    )
    def test_add_same_currency(self, a: Money, b: Money, expected: Money) -> None:
        assert a + b == expected

    def test_add_exact_decimal_no_float_drift(self) -> None:
        assert Money.parse("0.10") + Money.parse("0.20") == Money.parse("0.30")
        assert Money.parse("19.99") + Money.parse("0.01") == Money.parse("20.00")

    def test_add_algebraic_properties_and_non_mutation(self) -> None:
        a = Money(123, "USD")
        b = Money(-45, "USD")
        c = Money(678, "USD")

        assert a + b == b + a
        assert (a + b) + c == a + (b + c)
        assert a + b + c == Money(756, "USD")
        # Operands remain unchanged
        assert a == Money(123, "USD")
        assert b == Money(-45, "USD")
        assert c == Money(678, "USD")

    @pytest.mark.parametrize(
        ("a", "b"),
        [
            (Money(100, "USD"), Money(100, "EUR")),
            (Money(0, "USD"), Money(0, "EUR")),
            (Money(-50, "GBP"), Money(50, "JPY")),
            (Money(100, "USD"), Money(100, "usd")),
        ],
    )
    def test_add_currency_mismatch_raises_value_error(self, a: Money, b: Money) -> None:
        with pytest.raises(ValueError, match="currency mismatch"):
            _ = a + b


class TestMoneyAllocate:
    @pytest.mark.parametrize(
        ("cents", "ratios", "expected_cents"),
        [
            # Even splits
            (100, [1, 1], [50, 50]),
            (100, [1, 3], [25, 75]),
            (100, [3, 7], [30, 70]),
            (100, [1, 2, 1], [25, 50, 25]),
            # Uneven splits: remainders go 1 cent at a time to earliest parts
            (100, [1, 1, 1], [34, 33, 33]),
            (101, [1, 1, 1], [34, 34, 33]),
            (5, [3, 7], [2, 3]),
            (5, [7, 3], [4, 1]),
            (1, [1, 1, 1], [1, 0, 0]),
            (2, [1, 1, 1], [1, 1, 0]),
            (10, [1, 1, 1, 1, 1, 1, 1], [2, 2, 2, 1, 1, 1, 1]),
            # Single ratio
            (1234, [1], [1234]),
            (1234, [5], [1234]),
            (-1234, [7], [-1234]),
            # Zero amount
            (0, [1], [0]),
            (0, [1, 2, 3], [0, 0, 0]),
            # Ratios containing zeros alongside positive ratios
            (100, [0, 1, 1], [0, 50, 50]),
            (100, [1, 0, 1], [50, 0, 50]),
            (101, [1, 0, 1], [51, 0, 50]),
            (101, [0, 1, 1], [1, 50, 50]),
            (100, [0, 0, 5], [0, 0, 100]),
            # Negative amounts (floor division + earliest-part remainders preserve total)
            (-100, [1, 1], [-50, -50]),
            (-100, [1, 1, 1], [-33, -33, -34]),
            (-101, [1, 1, 1], [-33, -34, -34]),
            (-1, [1, 1], [0, -1]),
            (-5, [3, 7], [-1, -4]),
            # Scaled / unreduced ratios
            (100, [10, 20, 30], [17, 33, 50]),
            (100, [1, 2, 3], [17, 33, 50]),
            (100, [2500, 7500], [25, 75]),
            (100, [10**9, 10**9, 10**9], [34, 33, 33]),
        ],
    )
    def test_allocate_exact_results(
        self, cents: int, ratios: list[int], expected_cents: list[int]
    ) -> None:
        m = Money(cents, "USD")
        parts = m.allocate(ratios)
        assert parts == [Money(c, "USD") for c in expected_cents]
        assert reduce(operator.add, parts) == m

    def test_allocate_preserves_currency(self) -> None:
        m = Money(100, "EUR")
        parts = m.allocate([1, 2, 3])
        assert parts == [Money(17, "EUR"), Money(33, "EUR"), Money(50, "EUR")]
        assert all(p.currency == "EUR" for p in parts)

    def test_allocate_many_parts(self) -> None:
        m = Money(99, "USD")
        parts = m.allocate([1] * 100)
        assert len(parts) == 100
        assert parts[:99] == [Money(1, "USD")] * 99
        assert parts[99] == Money(0, "USD")
        assert reduce(operator.add, parts) == m

    def test_allocate_does_not_mutate_input_ratios(self) -> None:
        ratios = [1, 2, 3]
        snapshot = list(ratios)
        Money(100).allocate(ratios)
        assert ratios == snapshot

    @pytest.mark.parametrize(
        "cents",
        [-1000, -101, -7, -1, 0, 1, 2, 7, 100, 101, 9999, 10**12 + 3],
    )
    @pytest.mark.parametrize(
        "ratios",
        [
            [1],
            [1, 1],
            [1, 1, 1],
            [3, 7],
            [1, 2, 3, 4, 5],
            [0, 1, 2],
            [13, 17, 19, 23],
        ],
    )
    def test_allocate_total_always_equals_self(
        self, cents: int, ratios: list[int]
    ) -> None:
        m = Money(cents, "GBP")
        parts = m.allocate(ratios)
        assert len(parts) == len(ratios)
        assert all(p.currency == "GBP" for p in parts)
        assert reduce(operator.add, parts) == m

    @pytest.mark.parametrize(
        ("cents", "bad_ratios"),
        [
            # Empty ratios
            (100, []),
            (0, []),
            # All-zero ratios
            (100, [0]),
            (100, [0, 0, 0]),
            (0, [0, 0]),
            # Negative ratios (all negative, mixed with positive/zero sum, mixed with negative)
            (100, [-1]),
            (100, [-1, -2]),
            (100, [-1, 5]),
            (100, [-1, 1]),
            (100, [-5, 1]),
            (100, [0, -1]),
            (100, [3, -1, 2]),
            (-100, [-1, -1]),
        ],
    )
    def test_allocate_invalid_ratios_raise_value_error(
        self, cents: int, bad_ratios: list[int]
    ) -> None:
        with pytest.raises(ValueError, match="bad ratios"):
            Money(cents).allocate(bad_ratios)


class TestMoneyStr:
    @pytest.mark.parametrize(
        ("money", "expected"),
        [
            # Zero
            (Money(0), "0.00 USD"),
            (Money(-0), "0.00 USD"),
            (Money(0, "EUR"), "0.00 EUR"),
            # Positive values
            (Money(1), "0.01 USD"),
            (Money(5), "0.05 USD"),
            (Money(50), "0.50 USD"),
            (Money(99), "0.99 USD"),
            (Money(100), "1.00 USD"),
            (Money(105), "1.05 USD"),
            (Money(700), "7.00 USD"),
            (Money(1230), "12.30 USD"),
            (Money(1234), "12.34 USD"),
            (Money(123456), "1234.56 USD"),
            # Negative values (including sub-dollar negatives)
            (Money(-1), "-0.01 USD"),
            (Money(-5), "-0.05 USD"),
            (Money(-50), "-0.50 USD"),
            (Money(-99), "-0.99 USD"),
            (Money(-100), "-1.00 USD"),
            (Money(-105), "-1.05 USD"),
            (Money(-700), "-7.00 USD"),
            (Money(-1234), "-12.34 USD"),
            (Money(-123456), "-1234.56 USD"),
            # Other currencies & large values
            (Money(1234, "EUR"), "12.34 EUR"),
            (Money(-50, "GBP"), "-0.50 GBP"),
            (Money(99_999_999_999_999, "CHF"), "999999999999.99 CHF"),
            (Money(-99_999_999_999_999, "CHF"), "-999999999999.99 CHF"),
        ],
    )
    def test_str_formatting(self, money: Money, expected: str) -> None:
        assert str(money) == expected

    @pytest.mark.parametrize(
        "money",
        [
            Money(0, "USD"),
            Money(1, "USD"),
            Money(50, "EUR"),
            Money(1234, "GBP"),
            Money(-1, "USD"),
            Money(-5, "USD"),
            Money(-50, "EUR"),
            Money(-1234, "JPY"),
            Money(10**15 + 7, "CHF"),
            Money(-(10**15 + 7), "CHF"),
        ],
    )
    def test_str_parse_round_trip(self, money: Money) -> None:
        amount_part, currency_part = str(money).split(" ")
        assert Money.parse(amount_part, currency_part) == money

    @pytest.mark.parametrize(
        ("raw", "currency", "expected"),
        [
            ("7", "USD", "7.00 USD"),
            ("-0.5", "USD", "-0.50 USD"),
            ("-0.00", "USD", "0.00 USD"),
            ("  007.5  ", "EUR", "7.50 EUR"),
        ],
    )
    def test_parse_to_str_normalization(
        self, raw: str, currency: str, expected: str
    ) -> None:
        assert str(Money.parse(raw, currency)) == expected
