import pytest
from money import Money


class TestParse:
    def test_two_decimals(self):
        assert Money.parse("12.34") == Money(1234)

    def test_one_decimal_padded(self):
        assert Money.parse("-0.5") == Money(-50)

    def test_no_decimals(self):
        assert Money.parse("7") == Money(700)

    def test_zero(self):
        assert Money.parse("0") == Money(0)
        assert Money.parse("0.00") == Money(0)
        assert Money.parse("-0.00") == Money(0)

    def test_strips_whitespace(self):
        assert Money.parse("  1.23  ") == Money(123)

    def test_currency_argument(self):
        assert Money.parse("1.00", "EUR") == Money(100, "EUR")

    def test_default_currency_usd(self):
        assert Money.parse("1.00").currency == "USD"

    def test_leading_zeros_ok(self):
        assert Money.parse("007.5") == Money(750)

    @pytest.mark.parametrize(
        "bad",
        [
            "1.234",       # more than 2 decimals
            "1.",          # trailing dot without decimals
            ".5",          # missing whole part
            "",            # empty
            "abc",         # not a number
            "1,000.00",    # comma grouping
            "1 2",         # internal space
            "--1.00",      # double sign
            "1.00e3",      # exponent
            "1.2.3",       # multiple dots
            "+1.00",       # explicit plus not allowed
        ],
    )
    def test_bad_amounts_raise(self, bad):
        with pytest.raises(ValueError, match="bad amount"):
            Money.parse(bad)


class TestAdd:
    def test_basic(self):
        assert Money(100) + Money(250) == Money(350)

    def test_with_negatives(self):
        assert Money(100) + Money(-250) == Money(-150)
        assert Money(-100) + Money(-250) == Money(-350)

    def test_additive_identity(self):
        m = Money(42, "EUR")
        assert m + Money(0, "EUR") == m

    def test_result_keeps_currency(self):
        assert (Money(1, "GBP") + Money(2, "GBP")).currency == "GBP"

    def test_currency_mismatch_raises(self):
        with pytest.raises(ValueError, match="currency mismatch"):
            Money(1, "USD") + Money(1, "EUR")

    def test_original_unchanged(self):
        a = Money(100)
        b = Money(50)
        a + b
        assert a == Money(100)
        assert b == Money(50)


class TestAllocate:
    def test_exact_split(self):
        assert Money(100).allocate([1, 1]) == [Money(50), Money(50)]

    def test_uneven_ratios(self):
        assert Money(90).allocate([1, 2]) == [Money(30), Money(60)]

    def test_remainder_to_earliest_parts(self):
        # 100 // 3 = 33 each, remainder 1 goes to the first part
        assert Money(100).allocate([1, 1, 1]) == [Money(34), Money(33), Money(33)]

    def test_remainder_larger_than_one(self):
        # 10 // 3 = 3 each, remainder 1 -> first part gets 4
        assert Money(10).allocate([1, 1, 1]) == [Money(4), Money(3), Money(3)]
        # remainder of 2 -> parts 0 and 1
        assert Money(200).allocate([1, 1, 1]) == [Money(67), Money(67), Money(66)]

    def test_remainder_wraps_cyclically(self):
        # with negative amounts, floor division leaves a positive remainder
        # that can exceed the number of parts, exercising i % len(parts)
        # -100 split 3 ways: -100*1//3 = -34 each, sum -102, remainder 2 -> +1 to
        # parts 0 and 1 -> [-33, -33, -34]
        assert Money(-100).allocate([1, 1, 1]) == [Money(-33), Money(-33), Money(-34)]

    def test_single_ratio_gets_everything(self):
        assert Money(123).allocate([5]) == [Money(123)]
        assert Money(-123).allocate([1]) == [Money(-123)]

    def test_zero_ratio_gets_nothing(self):
        assert Money(10).allocate([1, 0, 1]) == [Money(5), Money(0), Money(5)]
        assert Money(11).allocate([1, 0]) == [Money(11), Money(0)]

    def test_total_always_equals_original(self):
        # invariant check across many combinations
        for cents in range(-50, 51):
            for ratios in ([1, 2, 3], [3, 1, 1], [1, 1, 1, 1, 1], [7]):
                parts = Money(cents).allocate(ratios)
                assert sum(p.cents for p in parts) == cents

    def test_preserves_currency(self):
        parts = Money(100, "EUR").allocate([1, 2])
        assert all(p.currency == "EUR" for p in parts)

    def test_empty_ratios_raises(self):
        with pytest.raises(ValueError, match="bad ratios"):
            Money(100).allocate([])

    def test_all_zero_ratios_raises(self):
        with pytest.raises(ValueError, match="bad ratios"):
            Money(100).allocate([0, 0])

    def test_negative_ratio_raises(self):
        with pytest.raises(ValueError, match="bad ratios"):
            Money(100).allocate([-1, 2])


class TestStr:
    def test_basic(self):
        assert str(Money(1234)) == "12.34 USD"

    def test_two_decimal_padding(self):
        assert str(Money(5)) == "0.05 USD"
        assert str(Money(50)) == "0.50 USD"

    def test_whole_amount(self):
        assert str(Money(700)) == "7.00 USD"

    def test_zero(self):
        assert str(Money(0)) == "0.00 USD"

    def test_negative(self):
        assert str(Money(-50)) == "-0.50 USD"
        assert str(Money(-1234)) == "-12.34 USD"
        assert str(Money(-1)) == "-0.01 USD"

    def test_other_currency(self):
        assert str(Money(990, "EUR")) == "9.90 EUR"

    def test_fstr_uses_str(self):
        assert f"{Money(150)}" == "1.50 USD"
