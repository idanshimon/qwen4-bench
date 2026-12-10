"""Thorough tests for IntervalSet (intervals.py)."""

import random

import pytest

from intervals import IntervalSet


# ----------------------------------------------------------------------
# Construction
# ----------------------------------------------------------------------
class TestConstruction:
    def test_empty(self):
        s = IntervalSet()
        assert len(s) == 0
        assert s.total() == 0
        assert list(s) == []
        assert not s

    def test_from_intervals(self):
        s = IntervalSet([(0, 2), (5, 8)])
        assert list(s) == [(0, 2), (5, 8)]

    def test_from_intervals_merges_unsorted_and_touching(self):
        s = IntervalSet([(5, 8), (0, 2), (2, 5)])
        assert list(s) == [(0, 8)]

    def test_from_intervals_drops_empty_ranges(self):
        s = IntervalSet([(3, 1), (0, 2), (5, 5), (4, 6)])
        assert list(s) == [(0, 2), (4, 6)]

    def test_from_items(self):
        s = IntervalSet(items=[1, 2, 3, 7])
        assert list(s) == [(1, 4), (7, 8)]
        assert 2 in s and 7 in s and 5 not in s


# ----------------------------------------------------------------------
# R1: add
# ----------------------------------------------------------------------
class TestAdd:
    def test_add_disjoint(self):
        s = IntervalSet()
        s.add(0, 2)
        s.add(5, 7)
        assert list(s) == [(0, 2), (5, 7)]

    def test_add_overlapping_merges(self):
        s = IntervalSet()
        s.add(0, 5)
        s.add(3, 8)
        assert list(s) == [(0, 8)]

    def test_add_touching_merges(self):
        """R1: [1,3) + [3,5) -> [1,5)."""
        s = IntervalSet()
        s.add(1, 3)
        s.add(3, 5)
        assert list(s) == [(1, 5)]
        assert len(s) == 1

    def test_add_touching_left(self):
        s = IntervalSet([(5, 8)])
        s.add(2, 5)
        assert list(s) == [(2, 8)]

    def test_add_contained_does_not_split(self):
        s = IntervalSet([(0, 10)])
        s.add(3, 5)
        assert list(s) == [(0, 10)]

    def test_add_covers_many_intervals(self):
        s = IntervalSet([(0, 2), (4, 6), (8, 10), (12, 14)])
        s.add(1, 13)
        assert list(s) == [(0, 14)]

    def test_add_contiguous_run(self):
        s = IntervalSet()
        for i in range(20):
            s.add(i, i + 1)
        assert list(s) == [(0, 20)]

    def test_add_after_last_interval(self):
        s = IntervalSet([(0, 5)])
        s.add(10, 12)
        assert list(s) == [(0, 5), (10, 12)]

    def test_add_before_first_interval(self):
        s = IntervalSet([(10, 12)])
        s.add(0, 5)
        assert list(s) == [(0, 5), (10, 12)]

    def test_add_negative(self):
        s = IntervalSet([(-5, -1)])
        s.add(-3, 2)
        assert list(s) == [(-5, 2)]


# ----------------------------------------------------------------------
# R2: remove
# ----------------------------------------------------------------------
class TestRemove:
    def test_remove_full_interval(self):
        s = IntervalSet([(0, 5), (8, 12)])
        s.remove(0, 5)
        assert list(s) == [(8, 12)]

    def test_remove_splits(self):
        s = IntervalSet([(0, 10)])
        s.remove(3, 5)
        assert list(s) == [(0, 3), (5, 10)]

    def test_remove_trims_left(self):
        s = IntervalSet([(0, 10)])
        s.remove(0, 4)
        assert list(s) == [(4, 10)]

    def test_remove_trims_right(self):
        s = IntervalSet([(0, 10)])
        s.remove(4, 100)
        assert list(s) == [(0, 4)]

    def test_remove_nothing(self):
        s = IntervalSet([(0, 2), (5, 7)])
        s.remove(3, 4)
        assert list(s) == [(0, 2), (5, 7)]

    def test_remove_covers_many(self):
        s = IntervalSet([(0, 2), (4, 6), (8, 10), (12, 14)])
        s.remove(1, 13)
        assert list(s) == [(0, 1), (13, 14)]

    def test_remove_everything(self):
        s = IntervalSet([(0, 2), (4, 6), (8, 10)])
        s.remove(-100, 100)
        assert list(s) == []
        assert len(s) == 0
        assert not s

    def test_remove_then_readd(self):
        s = IntervalSet()
        s.add(0, 10)
        s.remove(2, 4)
        s.add(2, 4)
        assert list(s) == [(0, 10)]

    def test_remove_touching_does_not_merge(self):
        s = IntervalSet([(0, 5), (5, 10)])  # can't happen via add, but ctor merges
        # via ctor these merge; build disjoint manually:
        s = IntervalSet([(0, 5), (6, 10)])
        s.remove(5, 6)
        assert list(s) == [(0, 5), (6, 10)]

    def test_remove_multiple_successive(self):
        s = IntervalSet([(0, 20)])
        s.remove(5, 7)
        s.remove(10, 12)
        assert list(s) == [(0, 5), (7, 10), (12, 20)]


# ----------------------------------------------------------------------
# R3: empty / inverted ranges are no-ops
# ----------------------------------------------------------------------
class TestNoOpRanges:
    def test_add_empty(self):
        s = IntervalSet([(0, 5)])
        s.add(1, 1)
        s.add(3, 2)  # inverted
        assert list(s) == [(0, 5)]

    def test_remove_empty(self):
        s = IntervalSet([(0, 5)])
        s.remove(2, 2)
        s.remove(4, 1)  # inverted
        assert list(s) == [(0, 5)]

    def test_add_empty_to_empty_set(self):
        s = IntervalSet()
        s.add(5, 5)
        assert len(s) == 0
        assert list(s) == []


# ----------------------------------------------------------------------
# R4: membership and sizes
# ----------------------------------------------------------------------
class TestMembershipAndSizes:
    def test_contains(self):
        s = IntervalSet([(0, 5), (10, 15)])
        for x in range(-2, 20):
            assert (x in s) == (0 <= x < 5 or 10 <= x < 15)

    def test_len_is_interval_count(self):
        s = IntervalSet([(0, 100)])
        assert len(s) == 1  # one interval, 100 integers

    def test_total_counts_integers(self):
        s = IntervalSet([(0, 5), (10, 13)])
        assert s.total() == 5 + 3

    def test_total_empty(self):
        assert IntervalSet().total() == 0


# ----------------------------------------------------------------------
# R5: iteration and equality
# ----------------------------------------------------------------------
class TestIterationAndEquality:
    def test_iter_yields_tuples_ascending(self):
        s = IntervalSet([(10, 12), (0, 3), (20, 21)])
        out = list(s)
        assert out == [(0, 3), (10, 12), (20, 21)]
        assert all(isinstance(t, tuple) for t in out)
        assert out == sorted(out)

    def test_iteration_is_lazy_but_stable(self):
        s = IntervalSet([(0, 2), (4, 6)])
        it = iter(s)
        assert next(it) == (0, 2)
        # mutation during iteration of a snapshot generator is fine because
        # the generator reads the list lazily; we only assert fresh iteration
        assert list(s) == [(0, 2), (4, 6)]

    def test_equality(self):
        a = IntervalSet([(0, 2), (5, 8)])
        b = IntervalSet([(5, 8), (0, 2)])
        c = IntervalSet([(0, 3), (5, 8)])
        assert a == b
        assert a != c
        assert a != "not an interval set"  # NotImplemented -> falls back to identity

    def test_equality_empty(self):
        assert IntervalSet() == IntervalSet()

    def test_hash_equal_sets(self):
        a = IntervalSet([(0, 2), (5, 8)])
        b = IntervalSet([(0, 2), (5, 8)])
        assert hash(a) == hash(b)
        assert len({a, b}) == 1


# ----------------------------------------------------------------------
# R6: union / intersection / difference
# ----------------------------------------------------------------------
class TestSetAlgebra:
    def test_union(self):
        a = IntervalSet([(0, 2), (5, 7)])
        b = IntervalSet([(1, 6)])
        u = a | b
        assert list(u) == [(0, 7)]

    def test_union_disjoint(self):
        a = IntervalSet([(0, 2)])
        b = IntervalSet([(4, 6)])
        assert list(a | b) == [(0, 2), (4, 6)]

    def test_union_touching(self):
        a = IntervalSet([(0, 5)])
        b = IntervalSet([(5, 10)])
        assert list(a | b) == [(0, 10)]

    def test_intersection(self):
        a = IntervalSet([(0, 5), (10, 15)])
        b = IntervalSet([(3, 12)])
        assert list(a & b) == [(3, 5), (10, 12)]

    def test_intersection_empty(self):
        a = IntervalSet([(0, 5)])
        b = IntervalSet([(5, 10)])
        assert list(a & b) == []

    def test_difference(self):
        a = IntervalSet([(0, 10)])
        b = IntervalSet([(3, 5)])
        assert list(a - b) == [(0, 3), (5, 10)]

    def test_difference_whole(self):
        a = IntervalSet([(0, 10)])
        b = IntervalSet([(-10, 10)])
        assert list(a - b) == []

    def test_difference_disjoint_unchanged(self):
        a = IntervalSet([(0, 5)])
        b = IntervalSet([(10, 12)])
        assert list(a - b) == [(0, 5)]

    def test_operators_return_new_objects(self):
        a = IntervalSet([(0, 5)])
        b = IntervalSet([(3, 8)])
        _ = a | b
        _ = a & b
        _ = a - b
        assert list(a) == [(0, 5)]
        assert list(b) == [(3, 8)]

    def test_operators_do_not_share_state(self):
        a = IntervalSet([(0, 5)])
        u = a | a
        u.add(100, 101)
        assert list(a) == [(0, 5)]

    def test_union_method_matches_operator(self):
        a = IntervalSet([(0, 5)])
        b = IntervalSet([(4, 6)])
        assert a.union(b) == (a | b)

    def test_op_with_non_intervalset(self):
        a = IntervalSet([(0, 5)])
        with pytest.raises(TypeError):
            a | 3
        with pytest.raises(TypeError):
            a & 3
        with pytest.raises(TypeError):
            a - 3

    def test_algebra_commutativity_union(self):
        a = IntervalSet([(0, 3), (7, 9)])
        b = IntervalSet([(2, 8)])
        assert a | b == b | a

    def test_algebra_intersection_commutative(self):
        a = IntervalSet([(0, 3), (7, 9)])
        b = IntervalSet([(2, 8)])
        assert a & b == b & a


# ----------------------------------------------------------------------
# R7: gaps
# ----------------------------------------------------------------------
class TestGaps:
    def test_gaps_basic(self):
        s = IntervalSet([(2, 5), (8, 10)])
        assert s.gaps(0, 12) == [(0, 2), (5, 8), (10, 12)]

    def test_gaps_full_cover(self):
        s = IntervalSet([(0, 10)])
        assert s.gaps(0, 10) == []

    def test_gaps_beyond_end(self):
        s = IntervalSet([(2, 4)])
        assert s.gaps(0, 10) == [(0, 2), (4, 10)]

    def test_gaps_clipped_to_window(self):
        s = IntervalSet([(2, 5)])
        assert s.gaps(0, 3) == [(0, 2)]

    def test_gaps_outside_window(self):
        s = IntervalSet([(20, 25)])
        assert s.gaps(0, 10) == [(0, 10)]

    def test_gaps_empty_window(self):
        s = IntervalSet([(0, 5)])
        assert s.gaps(3, 3) == []
        assert s.gaps(5, 1) == []

    def test_gaps_empty_set(self):
        assert IntervalSet().gaps(0, 5) == [(0, 5)]

    def test_gaps_result_does_not_mutate(self):
        s = IntervalSet([(2, 5)])
        before = list(s)
        s.gaps(0, 10)
        assert list(s) == before


# ----------------------------------------------------------------------
# R8 / stress: randomized cross-check against a plain set
# ----------------------------------------------------------------------
@pytest.mark.parametrize("seed", range(10))
def test_randomized_against_set(seed):
    rng = random.Random(seed)
    s2 = IntervalSet()
    model2 = set()
    for _ in range(300):
        lo = rng.randint(-20, 20)
        hi = lo + rng.randint(0, 8)
        if rng.random() < 0.5:
            s2.add(lo, hi)
            model2.update(range(lo, hi))
        else:
            s2.remove(lo, hi)
            model2.difference_update(range(lo, hi))
    covered = set()
    for a, b in s2:
        covered.update(range(a, b))
    assert covered == model2
    assert s2.total() == len(model2)
    # membership spot checks
    for x in range(-25, 30):
        assert (x in s2) == (x in model2)
    # gaps consistency
    for lo in range(-22, 22, 3):
        for hi in range(lo, 26, 4):
            gaps = s2.gaps(lo, hi)
            assert gaps == sorted(gaps)
            for g_lo, g_hi in gaps:
                assert all(x not in model2 for x in range(g_lo, g_hi))
            covered_in_window = {x for x in range(lo, hi) if x in model2}
            gap_set = {x for a, b in gaps for x in range(a, b)}
            assert gap_set | covered_in_window == set(range(lo, hi))
            assert not (gap_set & covered_in_window)


def test_invariants_hold_after_random_ops():
    """Sorted, disjoint, non-touching invariant must hold at all times."""
    rng = random.Random(1234)
    s = IntervalSet()
    for _ in range(2000):
        lo = rng.randint(-50, 50)
        hi = lo + rng.randint(0, 10)
        if rng.random() < 0.5:
            s.add(lo, hi)
        else:
            s.remove(lo, hi)
        iv = list(s)
        for i in range(len(iv) - 1):
            a_end = iv[i][1]
            b_start = iv[i + 1][0]
            assert a_end < b_start, f"not disjoint/non-touching: {iv}"
        for a, b in iv:
            assert a < b


def test_large_scale_performance_sanity():
    """O(log n + k): many adds should stay fast (linear-ish overall)."""
    import time

    s = IntervalSet()
    n = 50_000
    t0 = time.time()
    for i in range(n):
        s.add(2 * i, 2 * i + 1)  # interleaved with single-point gaps -> no merge
    elapsed = time.time() - t0
    assert len(s) == n
    assert s.total() == n
    # random point removals
    rng = random.Random(0)
    removed = set()
    t0 = time.time()
    while len(removed) < 10_000:
        removed.add(rng.randrange(n))
    for i in removed:
        s.remove(2 * i, 2 * i + 1)
    elapsed2 = time.time() - t0
    assert s.total() == n - len(removed)
    assert elapsed + elapsed2 < 30  # generous bound; catches O(n^2) blowups


def test_contains_performance_sanity():
    s = IntervalSet()
    for i in range(20_000):
        s.add(i * 3, i * 3 + 1)
    for i in range(0, 60_000, 7):
        assert (i in s) == (i % 3 == 0)


def test_copy_is_independent():
    s = IntervalSet([(0, 10)])
    c = s.copy()
    c.add(20, 30)
    assert list(s) == [(0, 10)]
    assert list(c) == [(0, 10), (20, 30)]


def test_repr():
    s = IntervalSet([(0, 2), (5, 9)])
    assert repr(s) == "IntervalSet([(0, 2), (5, 9)])"


def test_bool():
    assert not IntervalSet()
    assert IntervalSet([(0, 1)])


def test_add_merge_chain_performance():
    """Adding growing intervals that each merge into a huge one stays fast."""
    s = IntervalSet()
    s.add(0, 10**7)
    for i in range(5_000):
        s.add(i, i + 1)  # each merges into the giant interval
    assert list(s) == [(0, 10**7)]
