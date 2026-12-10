"""Thorough test suite for intervals.IntervalSet."""

from __future__ import annotations

import random
import time

import pytest

from intervals import IntervalSet


def assert_invariants(s: IntervalSet) -> None:
    """Verify canonical representation invariants of an IntervalSet."""
    items = list(s)
    assert len(s) == len(items)
    total = 0
    for i, (start, end) in enumerate(items):
        assert start < end, f"Non-positive interval: {(start, end)}"
        if i > 0:
            prev_end = items[i - 1][1]
            assert prev_end < start, (
                f"Intervals not strictly disjoint and non-touching: "
                f"{items[i - 1]} and {(start, end)}"
            )
        total += end - start
    assert s.total() == total


def oracle_to_intervals(pts: set[int]) -> list[tuple[int, int]]:
    """Convert a finite set of ints into canonical half-open intervals."""
    if not pts:
        return []
    ordered = sorted(pts)
    res: list[tuple[int, int]] = []
    start = prev = ordered[0]
    for x in ordered[1:]:
        if x == prev + 1:
            prev = x
        else:
            res.append((start, prev + 1))
            start = prev = x
    res.append((start, prev + 1))
    return res


# ---------------------------------------------------------------------------
# Basic & Construction
# ---------------------------------------------------------------------------


def test_empty_set():
    s = IntervalSet()
    assert_invariants(s)
    assert len(s) == 0
    assert s.total() == 0
    assert not bool(s)
    assert list(s) == []
    assert 0 not in s
    assert -1 not in s
    assert 1 not in s
    assert s == IntervalSet()
    assert repr(s) == "IntervalSet([])"


def test_init_from_iterable_merges_and_ignores_invalid():
    s = IntervalSet([(5, 8), (1, 3), (3, 5), (10, 10), (15, 12), (2, 4), (20, 22)])
    assert_invariants(s)
    assert list(s) == [(1, 8), (20, 22)]
    assert len(s) == 2
    assert s.total() == 9


def test_init_from_generator():
    s = IntervalSet((i, i + 1) for i in [4, 2, 3, 10])
    assert_invariants(s)
    assert list(s) == [(2, 5), (10, 11)]


def test_init_copy_from_interval_set_is_independent():
    s = IntervalSet([(1, 5), (10, 15)])
    t = IntervalSet(s)
    assert s == t
    assert s is not t
    t.add(5, 10)
    assert list(t) == [(1, 15)]
    assert list(s) == [(1, 5), (10, 15)]


# ---------------------------------------------------------------------------
# R1: add
# ---------------------------------------------------------------------------


def test_add_disjoint_various_orders():
    s = IntervalSet()
    s.add(10, 12)
    s.add(1, 3)
    s.add(5, 7)
    s.add(-10, -5)
    s.add(20, 25)
    assert_invariants(s)
    assert list(s) == [(-10, -5), (1, 3), (5, 7), (10, 12), (20, 25)]
    assert len(s) == 5
    assert s.total() == 5 + 2 + 2 + 2 + 5


def test_add_touching_intervals_merge():
    s = IntervalSet()
    s.add(1, 3)
    s.add(3, 5)
    assert_invariants(s)
    assert list(s) == [(1, 5)]
    assert len(s) == 1
    assert s.total() == 4

    # Touch on left
    s.add(-2, 1)
    assert_invariants(s)
    assert list(s) == [(-2, 5)]

    # Bridge a gap by touching both sides
    s.add(10, 12)
    s.add(5, 10)
    assert_invariants(s)
    assert list(s) == [(-2, 12)]
    assert s.total() == 14


def test_add_overlapping_cases():
    s = IntervalSet([(10, 20)])

    # Fully contained (no-op)
    s.add(12, 18)
    assert list(s) == [(10, 20)]
    assert s.total() == 10

    # Exact duplicate (no-op)
    s.add(10, 20)
    assert list(s) == [(10, 20)]
    assert s.total() == 10

    # Partial left overlap
    s.add(5, 15)
    assert list(s) == [(5, 20)]
    assert s.total() == 15

    # Partial right overlap
    s.add(18, 25)
    assert list(s) == [(5, 25)]
    assert s.total() == 20

    # Superset
    s.add(0, 30)
    assert list(s) == [(0, 30)]
    assert s.total() == 30
    assert_invariants(s)


def test_add_merges_multiple_intervals():
    s = IntervalSet([(1, 2), (4, 5), (7, 8), (10, 11), (15, 16)])
    s.add(2, 10)
    assert_invariants(s)
    assert list(s) == [(1, 11), (15, 16)]
    assert s.total() == 11

    # Merge all
    s.add(0, 20)
    assert_invariants(s)
    assert list(s) == [(0, 20)]
    assert s.total() == 20


def test_add_huge_integers():
    big = 10**30
    s = IntervalSet()
    s.add(-big, 0)
    s.add(0, big)
    assert_invariants(s)
    assert list(s) == [(-big, big)]
    assert s.total() == 2 * big
    assert -big in s
    assert (big - 1) in s
    assert big not in s
    assert (-big - 1) not in s


# ---------------------------------------------------------------------------
# R2: remove
# ---------------------------------------------------------------------------


def test_remove_from_empty():
    s = IntervalSet()
    s.remove(0, 10)
    assert_invariants(s)
    assert list(s) == []


def test_remove_no_overlap_including_touching():
    s = IntervalSet([(1, 3), (5, 7), (10, 12)])
    s.remove(-5, 1)  # touches left of [1, 3)
    s.remove(3, 5)  # touches both [1, 3) and [5, 7)
    s.remove(7, 10)  # touches both [5, 7) and [10, 12)
    s.remove(12, 20)  # touches right of [10, 12)
    s.remove(8, 9)  # strictly inside gap
    assert_invariants(s)
    assert list(s) == [(1, 3), (5, 7), (10, 12)]
    assert s.total() == 6


def test_remove_split_single_interval():
    s = IntervalSet([(0, 10)])
    s.remove(3, 7)
    assert_invariants(s)
    assert list(s) == [(0, 3), (7, 10)]
    assert len(s) == 2
    assert s.total() == 6

    # Single-point split
    s.remove(1, 2)
    assert_invariants(s)
    assert list(s) == [(0, 1), (2, 3), (7, 10)]
    assert s.total() == 5


def test_remove_trim_prefix_and_suffix():
    s = IntervalSet([(0, 10), (20, 30)])
    # Prefix trim of first
    s.remove(-5, 3)
    assert list(s) == [(3, 10), (20, 30)]
    assert s.total() == 17

    # Suffix trim of first
    s.remove(8, 15)
    assert list(s) == [(3, 8), (20, 30)]
    assert s.total() == 15

    # Exact prefix trim
    s.remove(20, 22)
    assert list(s) == [(3, 8), (22, 30)]
    assert s.total() == 13

    # Exact suffix trim
    s.remove(28, 30)
    assert list(s) == [(3, 8), (22, 28)]
    assert s.total() == 11
    assert_invariants(s)


def test_remove_exact_and_multi_interval_spans():
    # Exact match single interval
    s = IntervalSet([(1, 3), (5, 7), (10, 12)])
    s.remove(5, 7)
    assert list(s) == [(1, 3), (10, 12)]
    assert s.total() == 4

    # Two intervals trimmed at both ends (hi - lo == 2, rep_len == 2)
    s = IntervalSet([(1, 5), (10, 15)])
    s.remove(3, 12)
    assert_invariants(s)
    assert list(s) == [(1, 3), (12, 15)]
    assert s.total() == 5

    # Many intervals: trims both boundaries, deletes interior intervals
    s = IntervalSet([(0, 5), (10, 15), (20, 25), (30, 35)])
    s.remove(2, 32)
    assert_invariants(s)
    assert list(s) == [(0, 2), (32, 35)]
    assert s.total() == 5

    # Many intervals: only left remnant
    s = IntervalSet([(0, 5), (10, 15), (20, 25)])
    s.remove(2, 30)
    assert_invariants(s)
    assert list(s) == [(0, 2)]
    assert s.total() == 2

    # Many intervals: only right remnant
    s = IntervalSet([(0, 5), (10, 15), (20, 25)])
    s.remove(-5, 22)
    assert_invariants(s)
    assert list(s) == [(22, 25)]
    assert s.total() == 3

    # Remove everything
    s = IntervalSet([(0, 5), (10, 15), (20, 25)])
    s.remove(0, 25)
    assert_invariants(s)
    assert list(s) == []
    assert len(s) == 0
    assert s.total() == 0


# ---------------------------------------------------------------------------
# R3: Empty or inverted ranges are a no-op
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("start,end", [(0, 0), (5, 5), (-3, -3), (5, 4), (10, -10)])
def test_empty_and_inverted_ranges_noop(start, end):
    s = IntervalSet()
    s.add(start, end)
    assert list(s) == []
    assert s.total() == 0

    s = IntervalSet([(1, 10)])
    s.add(start, end)
    assert list(s) == [(1, 10)]
    assert s.total() == 9

    s.remove(start, end)
    assert list(s) == [(1, 10)]
    assert s.total() == 9
    assert_invariants(s)


# ---------------------------------------------------------------------------
# R4: Membership, len, total
# ---------------------------------------------------------------------------


def test_membership_half_open_boundaries():
    s = IntervalSet([(-5, -2), (0, 1), (5, 10)])
    expected_in = {-5, -4, -3, 0, 5, 6, 7, 8, 9}
    for x in range(-10, 15):
        assert (x in s) is (x in expected_in), f"Mismatch for {x}"


def test_membership_non_integer_types():
    s = IntervalSet([(0, 5)])
    assert 1.5 not in s
    assert 0.1 not in s
    assert 4.9999 not in s
    assert 2.0 in s
    assert 5.0 not in s
    assert True in s  # 1 in s
    assert False in s  # 0 in s
    assert "2" not in s
    assert None not in s
    assert (0, 5) not in s
    assert float("nan") not in s
    assert float("inf") not in s
    assert float("-inf") not in s


# ---------------------------------------------------------------------------
# R5: Iteration and equality
# ---------------------------------------------------------------------------


def test_iteration_ascending_and_repeatable():
    s = IntervalSet([(10, 12), (-3, 0), (4, 6)])
    first_pass = list(s)
    second_pass = list(s)
    assert first_pass == [(-3, 0), (4, 6), (10, 12)]
    assert second_pass == first_pass
    assert all(isinstance(item, tuple) and len(item) == 2 for item in first_pass)


def test_equality():
    a = IntervalSet([(1, 3), (3, 5), (10, 15)])
    b = IntervalSet([(1, 15)])
    b.remove(5, 10)
    assert a == b
    assert not (a != b)

    c = IntervalSet([(1, 5), (10, 14)])
    assert a != c
    assert not (a == c)

    # Non-IntervalSet comparisons
    assert (a == [(1, 5), (10, 15)]) is False
    assert (a != [(1, 5), (10, 15)]) is True
    assert (a == None) is False  # noqa: E711
    assert (a == set()) is False


# ---------------------------------------------------------------------------
# R6: Set operations |, &, -
# ---------------------------------------------------------------------------


def test_union_operator():
    a = IntervalSet([(1, 3), (7, 10), (15, 20)])
    b = IntervalSet([(3, 5), (8, 12), (25, 30)])
    a_snap = list(a)
    b_snap = list(b)

    u = a | b
    assert_invariants(u)
    assert list(u) == [(1, 5), (7, 12), (15, 20), (25, 30)]
    assert u.total() == 4 + 5 + 5 + 5
    # Originals unmodified
    assert list(a) == a_snap
    assert list(b) == b_snap
    assert u is not a and u is not b

    # With empty set returns new copy
    empty = IntervalSet()
    u1 = a | empty
    u2 = empty | a
    assert u1 == a and u1 is not a
    assert u2 == a and u2 is not a
    u1.add(100, 200)
    assert list(a) == a_snap

    # Self union returns new copy
    u_self = a | a
    assert u_self == a and u_self is not a


def test_intersection_operator():
    a = IntervalSet([(1, 5), (10, 20), (30, 40)])
    b = IntervalSet([(0, 1), (3, 12), (15, 18), (20, 30), (35, 50)])
    a_snap = list(a)
    b_snap = list(b)

    inter = a & b
    assert_invariants(inter)
    assert list(inter) == [(3, 5), (10, 12), (15, 18), (35, 40)]
    assert inter.total() == 2 + 2 + 3 + 5
    # Originals unmodified
    assert list(a) == a_snap
    assert list(b) == b_snap
    assert inter is not a and inter is not b

    # Touching only -> empty intersection
    assert (IntervalSet([(1, 3)]) & IntervalSet([(3, 5)])) == IntervalSet()

    # With empty set
    assert (a & IntervalSet()) == IntervalSet()
    assert (IntervalSet() & a) == IntervalSet()

    # Self intersection returns new copy
    i_self = a & a
    assert i_self == a and i_self is not a


def test_difference_operator():
    a = IntervalSet([(0, 10), (15, 20), (25, 35)])
    b = IntervalSet([(-5, 0), (2, 4), (6, 8), (12, 30), (35, 40)])
    a_snap = list(a)
    b_snap = list(b)

    diff = a - b
    assert_invariants(diff)
    assert list(diff) == [(0, 2), (4, 6), (8, 10), (30, 35)]
    assert diff.total() == 2 + 2 + 2 + 5
    # Originals unmodified
    assert list(a) == a_snap
    assert list(b) == b_snap
    assert diff is not a and diff is not b

    # With empty set returns new copy
    empty = IntervalSet()
    d1 = a - empty
    assert d1 == a and d1 is not a
    d1.add(100, 101)
    assert list(a) == a_snap

    assert (empty - a) == empty
    assert (a - a) == empty


def test_set_operators_invalid_type_raises_type_error():
    s = IntervalSet([(1, 5)])
    with pytest.raises(TypeError):
        _ = s | [(1, 5)]  # type: ignore[operator]
    with pytest.raises(TypeError):
        _ = s & [(1, 5)]  # type: ignore[operator]
    with pytest.raises(TypeError):
        _ = s - [(1, 5)]  # type: ignore[operator]


def test_set_algebraic_laws():
    a = IntervalSet([(0, 5), (10, 18), (25, 30)])
    b = IntervalSet([(3, 12), (20, 27)])
    c = IntervalSet([(4, 7), (15, 26)])
    empty = IntervalSet()

    # Commutativity
    assert (a | b) == (b | a)
    assert (a & b) == (b & a)

    # Associativity
    assert ((a | b) | c) == (a | (b | c))
    assert ((a & b) & c) == (a & (b & c))

    # Distributivity
    assert (a & (b | c)) == ((a & b) | (a & c))
    assert (a | (b & c)) == ((a | b) & (a | c))

    # Partition & difference identities
    assert ((a - b) | (a & b)) == a
    assert ((a - b) & b) == empty
    assert (a - (b | c)) == ((a - b) - c)
    assert ((a | b) - c) == ((a - c) | (b - c))


# ---------------------------------------------------------------------------
# R7: gaps
# ---------------------------------------------------------------------------


def test_gaps_basic_and_edges():
    s = IntervalSet([(1, 3), (5, 7), (10, 12)])

    # Empty or inverted range
    assert s.gaps(5, 5) == []
    assert s.gaps(10, 2) == []

    # Enclosing all intervals
    assert s.gaps(0, 15) == [(0, 1), (3, 5), (7, 10), (12, 15)]

    # Starting/ending inside intervals
    assert s.gaps(2, 11) == [(3, 5), (7, 10)]
    assert s.gaps(1, 12) == [(3, 5), (7, 10)]

    # Fully covered
    assert s.gaps(5, 7) == []
    assert s.gaps(5, 6) == []
    assert s.gaps(10, 12) == []

    # Exact gap
    assert s.gaps(3, 5) == [(3, 5)]
    assert s.gaps(7, 10) == [(7, 10)]

    # Completely outside all intervals
    assert s.gaps(-10, 0) == [(-10, 0)]
    assert s.gaps(-10, 1) == [(-10, 1)]
    assert s.gaps(12, 20) == [(12, 20)]
    assert s.gaps(15, 20) == [(15, 20)]

    # Empty set
    empty = IntervalSet()
    assert empty.gaps(0, 10) == [(0, 10)]
    assert empty.gaps(10, 0) == []


# ---------------------------------------------------------------------------
# Randomized Oracle Tests
# ---------------------------------------------------------------------------


def test_randomized_add_remove_oracle():
    rng = random.Random(42)
    s = IntervalSet()
    oracle: set[int] = set()

    for _ in range(1000):
        lo = rng.randint(-50, 50)
        hi = rng.randint(-50, 50)
        if rng.random() < 0.55:
            s.add(lo, hi)
            if lo < hi:
                oracle.update(range(lo, hi))
        else:
            s.remove(lo, hi)
            if lo < hi:
                oracle.difference_update(range(lo, hi))

        assert_invariants(s)
        assert list(s) == oracle_to_intervals(oracle)
        assert s.total() == len(oracle)

        # Spot-check membership & gaps
        x = rng.randint(-55, 55)
        assert (x in s) is (x in oracle)

        glo = rng.randint(-55, 55)
        ghi = rng.randint(-55, 55)
        expected_gaps = oracle_to_intervals(set(range(glo, ghi)) - oracle)
        assert s.gaps(glo, ghi) == expected_gaps


def test_randomized_set_operations_oracle():
    rng = random.Random(123)

    for _ in range(200):
        a = IntervalSet()
        b = IntervalSet()
        oa: set[int] = set()
        ob: set[int] = set()

        for _ in range(15):
            lo, hi = rng.randint(-30, 30), rng.randint(-30, 30)
            a.add(lo, hi)
            oa.update(range(lo, hi))
            lo, hi = rng.randint(-30, 30), rng.randint(-30, 30)
            b.add(lo, hi)
            ob.update(range(lo, hi))

        a_before = list(a)
        b_before = list(b)

        u = a | b
        inter = a & b
        diff_ab = a - b
        diff_ba = b - a

        assert_invariants(u)
        assert_invariants(inter)
        assert_invariants(diff_ab)
        assert_invariants(diff_ba)

        assert list(u) == oracle_to_intervals(oa | ob)
        assert list(inter) == oracle_to_intervals(oa & ob)
        assert list(diff_ab) == oracle_to_intervals(oa - ob)
        assert list(diff_ba) == oracle_to_intervals(ob - oa)

        # Originals untouched
        assert list(a) == a_before
        assert list(b) == b_before

        # gaps matches difference identity
        glo, ghi = rng.randint(-35, 35), rng.randint(-35, 35)
        assert a.gaps(glo, ghi) == list(IntervalSet([(glo, ghi)]) - a)


# ---------------------------------------------------------------------------
# R8: Algorithmic Complexity / Performance
# ---------------------------------------------------------------------------


def test_large_scale_performance():
    n = 50_000
    s = IntervalSet()

    # Build 50,000 disjoint intervals in ascending order
    t0 = time.perf_counter()
    for i in range(n):
        s.add(2 * i, 2 * i + 1)
    t_build = time.perf_counter() - t0
    assert len(s) == n
    assert s.total() == n
    assert t_build < 2.0

    # 100,000 membership lookups should be O(log n) each
    t0 = time.perf_counter()
    for i in range(0, 2 * n, 2):
        assert i in s
        assert (i + 1) not in s
    t_contains = time.perf_counter() - t0
    assert t_contains < 2.0

    # Local gaps query should be O(log n + k)
    t0 = time.perf_counter()
    for _ in range(1000):
        g = s.gaps(50_000, 50_020)
        assert len(g) == 10
    t_gaps = time.perf_counter() - t0
    assert t_gaps < 1.0

    # Single massive merge collapses all 50,000 intervals in O(n)
    t0 = time.perf_counter()
    s.add(0, 2 * n)
    t_merge = time.perf_counter() - t0
    assert len(s) == 1
    assert s.total() == 2 * n
    assert t_merge < 1.0
