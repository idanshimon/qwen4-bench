"""Tests for money.Money."""
from dataclasses import FrozenInstanceError
from functools import reduce
import operator

import pytest

from money import Money


class TestMoneyBasics:
    def test_default_currency_is_usd(self):
        m = Money(100)
        assert m.cents == 100
        assert m.currency == "USD"

    def test_custom_currency(self):
        m = Money(250, "EUR")
        assert m.cents == 250
        assert m.currency == "EUR"

    def test_equality_and_hashing(self):
        assert Money(100, "USD") == Money(100)
        assert Money(100, "USD") != Money(100, "EUR")
        assert Money(100, "USD") != Money(101, "USD")
        assert len({Money(50, "USD"), Money(50, "USD"), Money(50, "EUR")}) == 2

    def test_immutable(self):
        m = Money(100)
        with pytest.raises(FrozenInstanceError):
            m.cents = 200  # type: ignore[misc]
        with pytest.raises(FrozenInstanceError):
            m.currency = "EUR"  # type: ignore[misc]


class TestParse:
    @pytest.mark.parametrize(
        ("text", "expected_cents"),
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
            ("0.05", 5),
            ("-0.05", -5),
            ("1.2", 120),
            ("-1.2", -120),
            ("-10", -1000),
            ("-12.34", -1234),
            ("007.05", 705),
            ("  12.34  ", 1234),
            ("\t-0.5\n", -50),
            ("1000000000.99", 100000000099),
        ],
    )
    def test_parse_valid_amounts(self, text: str, expected_cents: int):
        result = Money.parse(text)
        assert result == Money(expected_cents, "USD")

    def test_parse_with_custom_currency(self):
        assert Money.parse("12.34", "EUR") == Money(1234, "EUR")
        assert Money.parse("-0.5", currency="GBP") == Money(-50, "GBP")

    @pytest.mark.parametrize(
        "bad_input",
        [
            "",
            "   ",
            "1.234",
            "0.001",
            "12.340",
            "-1.234",
            "12.",
            "-12.",
            ".5",
            ".50",
            "-.5",
            "+12.34",
            "+5",
            "abc",
            "$12.34",
            "1,000.00",
            "12.34 USD",
            "1.2.3",
            "--5",
            "1-2",
            "1 2.34",
            "- 5",
            "1\n2",
        ],
    )
    def test_parse_invalid_amounts_raise_value_error(self, bad_input: str):
        with pytest.raises(ValueError, match="bad amount"):
            Money.parse(bad_input)


class TestAdd:
    @pytest.mark.parametrize(
        ("a", "b", "expected"),
        [
            (Money(100), Money(250), Money(350)),
            (Money(100), Money(-40), Money(60)),
            (Money(50), Money(-50), Money(0)),
            (Money(30), Money(-50), Money(-20)),
            (Money(-10), Money(-25), Money(-35)),
            (Money(123), Money(0), Money(123)),
            (Money(0), Money(0), Money(0)),
            (Money(500, "EUR"), Money(250, "EUR"), Money(750, "EUR")),
            (Money(10**12, "JPY"), Money(10**12, "JPY"), Money(2 * 10**12, "JPY")),
        ],
    )
    def test_add_same_currency(self, a: Money, b: Money, expected: Money):
        assert a + b == expected
        assert b + a == expected

    def test_add_currency_mismatch_raises_value_error(self):
        with pytest.raises(ValueError, match="currency mismatch"):
            _ = Money(100, "USD") + Money(100, "EUR")

    def test_add_zero_with_currency_mismatch_raises_value_error(self):
        with pytest.raises(ValueError, match="currency mismatch"):
            _ = Money(0, "USD") + Money(0, "EUR")

    def test_add_currency_is_case_sensitive(self):
        with pytest.raises(ValueError, match="currency mismatch"):
            _ = Money(100, "USD") + Money(100, "usd")


class TestAllocate:
    def test_even_split_no_remainder(self):
        assert Money(100).allocate([1, 1]) == [Money(50), Money(50)]
        assert Money(90).allocate([1, 1, 1]) == [Money(30), Money(30), Money(30)]

    def test_remainder_distributed_one_cent_at_a_time_to_earliest_parts(self):
        assert Money(100).allocate([1, 1, 1]) == [Money(34), Money(33), Money(33)]
        assert Money(5).allocate([1, 1, 1]) == [Money(2), Money(2), Money(1)]
        assert Money(1).allocate([1, 1, 1]) == [Money(1), Money(0), Money(0)]
        assert Money(2).allocate([1, 1, 1, 1]) == [
            Money(1),
            Money(1),
            Money(0),
            Money(0),
        ]

    def test_unequal_ratios(self):
        assert Money(100).allocate([70, 30]) == [Money(70), Money(30)]
        assert Money(100).allocate([1, 2, 3]) == [Money(17), Money(33), Money(50)]
        assert Money(10).allocate([1, 3, 2]) == [Money(2), Money(5), Money(3)]

    def test_single_ratio(self):
        assert Money(123).allocate([1]) == [Money(123)]
        assert Money(123).allocate([5]) == [Money(123)]

    def test_zero_amount(self):
        assert Money(0).allocate([1, 2, 3]) == [Money(0), Money(0), Money(0)]

    def test_ratios_containing_zero(self):
        assert Money(100).allocate([0, 1, 1]) == [Money(0), Money(50), Money(50)]
        parts = Money(100).allocate([0, 1, 1, 1])
        assert parts == [Money(1), Money(33), Money(33), Money(33)]
        assert reduce(operator.add, parts) == Money(100)

    def test_negative_amounts(self):
        assert Money(-100).allocate([1, 1]) == [Money(-50), Money(-50)]
        parts = Money(-100).allocate([1, 1, 1])
        assert parts == [Money(-33), Money(-33), Money(-34)]
        assert reduce(operator.add, parts) == Money(-100)

        parts_neg5 = Money(-5).allocate([1, 1, 1])
        assert parts_neg5 == [Money(-1), Money(-2), Money(-2)]
        assert reduce(operator.add, parts_neg5) == Money(-5)

    def test_preserves_currency(self):
        parts = Money(100, "EUR").allocate([1, 1, 1])
        assert parts == [Money(34, "EUR"), Money(33, "EUR"), Money(33, "EUR")]

    @pytest.mark.parametrize("cents", [-101, -7, -1, 0, 1, 7, 100, 101, 9999])
    @pytest.mark.parametrize(
        "ratios",
        [[1], [1, 1], [1, 1, 1], [1, 2, 3], [0, 3, 7], [3, 5, 8, 13]],
    )
    def test_sum_of_parts_always_equals_self(self, cents: int, ratios: list[int]):
        m = Money(cents, "GBP")
        parts = m.allocate(ratios)
        assert len(parts) == len(ratios)
        assert all(p.currency == "GBP" for p in parts)
        assert reduce(operator.add, parts) == m

    @pytest.mark.parametrize(
        "bad_ratios",
        [
            [],
            [0],
            [0, 0, 0],
            [-1],
            [-1, -2],
            [2, -1],
            [1, -1],
            [0, -5],
        ],
    )
    def test_invalid_ratios_raise_value_error(self, bad_ratios: list[int]):
        with pytest.raises(ValueError, match="bad ratios"):
            Money(100).allocate(bad_ratios)


class TestStr:
    @pytest.mark.parametrize(
        ("money", "expected"),
        [
            (Money(0), "0.00 USD"),
            (Money(1), "0.01 USD"),
            (Money(5), "0.05 USD"),
            (Money(50), "0.50 USD"),
            (Money(100), "1.00 USD"),
            (Money(105), "1.05 USD"),
            (Money(1234), "12.34 USD"),
            (Money(-1), "-0.01 USD"),
            (Money(-5), "-0.05 USD"),
            (Money(-50), "-0.50 USD"),
            (Money(-100), "-1.00 USD"),
            (Money(-1234), "-12.34 USD"),
            (Money(1234, "EUR"), "12.34 EUR"),
            (Money(-5, "GBP"), "-0.05 GBP"),
            (Money(123456789, "CAD"), "1234567.89 CAD"),
        ],
    )
    def test_str_formatting(self, money: Money, expected: str):
        assert str(money) == expected

    @pytest.mark.parametrize("cents", [-12345, -100, -50, -5, -1, 0, 1, 5, 50, 100, 12345])
    def test_str_round_trips_with_parse(self, cents: int):
        m = Money(cents, "EUR")
        amount_part, currency_part = str(m).split()
        assert Money.parse(amount_part, currency_part) == m
