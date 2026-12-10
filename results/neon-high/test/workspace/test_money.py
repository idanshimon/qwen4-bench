"""Tests for Money in money.py."""
from dataclasses import FrozenInstanceError
from functools import reduce
import operator

import pytest

from money import Money


class TestMoneyBasics:
    def test_default_currency_is_usd(self):
        m = Money(500)
        assert m.cents == 500
        assert m.currency == "USD"

    def test_custom_currency(self):
        m = Money(500, "EUR")
        assert m.cents == 500
        assert m.currency == "EUR"

    def test_equality_and_hashing(self):
        a = Money(100, "USD")
        b = Money(100)
        c = Money(100, "EUR")
        d = Money(200, "USD")

        assert a == b
        assert hash(a) == hash(b)
        assert a != c
        assert a != d
        assert {a, b, c} == {Money(100, "USD"), Money(100, "EUR")}

    def test_immutability(self):
        m = Money(100, "USD")
        with pytest.raises(FrozenInstanceError):
            m.cents = 200  # type: ignore[misc]
        with pytest.raises(FrozenInstanceError):
            m.currency = "EUR"  # type: ignore[misc]


class TestParse:
    @pytest.mark.parametrize(
        ("raw", "expected_cents"),
        [
            ("12.34", 1234),
            ("-0.5", -50),
            ("7", 700),
            ("0", 0),
            ("0.0", 0),
            ("0.00", 0),
            ("-0", 0),
            ("-0.0", 0),
            ("-0.00", 0),
            ("0.01", 1),
            ("0.1", 10),
            ("0.10", 10),
            ("1.05", 105),
            ("1.5", 150),
            ("1.50", 150),
            ("-12.34", -1234),
            ("-7", -700),
            ("-0.01", -1),
            ("-0.05", -5),
            ("-0.50", -50),
            ("007.05", 705),
            ("  12.34  ", 1234),
            ("\t-0.5\n", -50),
            ("999999999999.99", 99999999999999),
            ("-999999999999.99", -99999999999999),
        ],
    )
    def test_valid_amounts(self, raw: str, expected_cents: int):
        m = Money.parse(raw)
        assert m == Money(expected_cents, "USD")

    def test_parse_custom_currency(self):
        assert Money.parse("12.34", "EUR") == Money(1234, "EUR")
        assert Money.parse("-0.5", currency="GBP") == Money(-50, "GBP")

    @pytest.mark.parametrize(
        "bad",
        [
            "",
            "   ",
            "12.345",
            "0.001",
            "-1.234",
            "12.",
            "0.",
            ".5",
            ".50",
            "-.5",
            "+12.34",
            "+5",
            "--5",
            "- 5",
            "abc",
            "$12.34",
            "1,000.00",
            "12.34 USD",
            "12 34",
            "1.2.3",
            "NaN",
            "inf",
        ],
    )
    def test_invalid_amounts_raise_value_error(self, bad: str):
        with pytest.raises(ValueError, match="bad amount"):
            Money.parse(bad)


class TestAdd:
    @pytest.mark.parametrize(
        ("a", "b", "expected"),
        [
            (Money(100), Money(250), Money(350)),
            (Money(0), Money(0), Money(0)),
            (Money(123), Money(0), Money(123)),
            (Money(0), Money(123), Money(123)),
            (Money(100), Money(-40), Money(60)),
            (Money(40), Money(-100), Money(-60)),
            (Money(100), Money(-100), Money(0)),
            (Money(-50), Money(-75), Money(-125)),
            (Money(100, "EUR"), Money(200, "EUR"), Money(300, "EUR")),
        ],
    )
    def test_add_same_currency(self, a: Money, b: Money, expected: Money):
        assert a + b == expected

    def test_exact_decimal_addition_without_float_drift(self):
        assert Money.parse("0.10") + Money.parse("0.20") == Money.parse("0.30")

    def test_add_does_not_mutate_operands(self):
        a = Money(100, "USD")
        b = Money(200, "USD")
        c = a + b
        assert a == Money(100, "USD")
        assert b == Money(200, "USD")
        assert c == Money(300, "USD")

    @pytest.mark.parametrize(
        ("a", "b"),
        [
            (Money(100, "USD"), Money(100, "EUR")),
            (Money(100, "EUR"), Money(100, "USD")),
            (Money(0, "USD"), Money(0, "EUR")),
            (Money(100, "USD"), Money(100, "usd")),
        ],
    )
    def test_add_currency_mismatch_raises_value_error(self, a: Money, b: Money):
        with pytest.raises(ValueError, match="currency mismatch"):
            _ = a + b


class TestAllocate:
    @pytest.mark.parametrize(
        ("cents", "ratios", "expected_cents"),
        [
            # Exact splits
            (100, [1, 1], [50, 50]),
            (100, [1, 3], [25, 75]),
            (100, [1, 2, 1], [25, 50, 25]),
            (123, [1], [123]),
            (123, [7], [123]),
            # Remainder goes one cent at a time to earliest parts
            (100, [1, 1, 1], [34, 33, 33]),
            (101, [1, 1, 1], [34, 34, 33]),
            (5, [1, 1, 1], [2, 2, 1]),
            (1, [1, 1, 1], [1, 0, 0]),
            (2, [1, 1, 1], [1, 1, 0]),
            (100, [1, 2, 3], [17, 33, 50]),
            (10, [1, 1, 1, 1], [3, 3, 2, 2]),
            # Zero amount
            (0, [1, 2, 3], [0, 0, 0]),
            (0, [1], [0]),
            # Zero ratio mixed with positive ratios
            (100, [0, 1], [0, 100]),
            (100, [1, 0], [100, 0]),
            (100, [0, 1, 1, 1], [1, 33, 33, 33]),
            # Negative amounts still sum to self with remainders to earliest parts
            (-100, [1, 1], [-50, -50]),
            (-100, [1, 1, 1], [-33, -33, -34]),
            (-101, [1, 1, 1], [-33, -34, -34]),
            (-1, [1, 1], [0, -1]),
        ],
    )
    def test_allocate_splits(self, cents: int, ratios: list[int], expected_cents: list[int]):
        m = Money(cents, "USD")
        parts = m.allocate(ratios)
        assert parts == [Money(c, "USD") for c in expected_cents]
        assert reduce(operator.add, parts) == m

    def test_allocate_preserves_currency(self):
        m = Money(100, "EUR")
        parts = m.allocate([1, 1, 1])
        assert parts == [Money(34, "EUR"), Money(33, "EUR"), Money(33, "EUR")]
        assert all(p.currency == "EUR" for p in parts)

    @pytest.mark.parametrize("cents", [-1000, -7, -1, 0, 1, 7, 100, 99999])
    @pytest.mark.parametrize(
        "ratios",
        [
            [1],
            [1, 1],
            [1, 1, 1],
            [1, 2, 3, 4],
            [3, 7, 11],
            [0, 5, 0, 2],
            [100, 1, 1],
        ],
    )
    def test_allocate_total_always_equals_self(self, cents: int, ratios: list[int]):
        m = Money(cents, "JPY")
        parts = m.allocate(ratios)
        assert len(parts) == len(ratios)
        assert all(p.currency == m.currency for p in parts)
        assert reduce(operator.add, parts) == m

    @pytest.mark.parametrize(
        "bad_ratios",
        [
            [],
            [0],
            [0, 0, 0],
            [-1],
            [-1, -2],
            [1, -1],
            [5, -1],
            [0, -1, 2],
        ],
    )
    def test_allocate_invalid_ratios_raise_value_error(self, bad_ratios: list[int]):
        with pytest.raises(ValueError, match="bad ratios"):
            Money(100).allocate(bad_ratios)


class TestStr:
    @pytest.mark.parametrize(
        ("money", "expected"),
        [
            (Money(0), "0.00 USD"),
            (Money(0, "EUR"), "0.00 EUR"),
            (Money(1), "0.01 USD"),
            (Money(5), "0.05 USD"),
            (Money(50), "0.50 USD"),
            (Money(100), "1.00 USD"),
            (Money(700), "7.00 USD"),
            (Money(1234), "12.34 USD"),
            (Money(1234, "GBP"), "12.34 GBP"),
            (Money(100000005), "1000000.05 USD"),
            (Money(-1), "-0.01 USD"),
            (Money(-5), "-0.05 USD"),
            (Money(-50), "-0.50 USD"),
            (Money(-100), "-1.00 USD"),
            (Money(-700), "-7.00 USD"),
            (Money(-1234), "-12.34 USD"),
            (Money(-99, "EUR"), "-0.99 EUR"),
        ],
    )
    def test_str_formatting(self, money: Money, expected: str):
        assert str(money) == expected

    @pytest.mark.parametrize(
        "money",
        [
            Money(0, "USD"),
            Money(1, "USD"),
            Money(50, "EUR"),
            Money(1234, "GBP"),
            Money(-1, "USD"),
            Money(-50, "CAD"),
            Money(-123456, "AUD"),
        ],
    )
    def test_str_parse_round_trip(self, money: Money):
        amount_str, currency_str = str(money).split(" ")
        assert currency_str == money.currency
        assert Money.parse(amount_str, currency_str) == money
