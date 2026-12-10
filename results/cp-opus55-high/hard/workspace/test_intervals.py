import random

import pytest

from intervals import IntervalSet


def make(*ivs):
    s = IntervalSet()
    for a, b in ivs:
        s.add(a, b)
    return s


def to_set(s):
    return {x for a, b in s for x in range(a, b)}


def from_points(points):
    """Canonical interval list for a set of integers (brute-force reference)."""
    out = []
    for x in sorted(points):
        if out and out[-1][1] == x:
            out[-1][1] = x + 1
        else:
            out.append([x, x + 1])
    return [tuple(p) for p in out]


def assert_invariants(s):
    ivs = list(s)
    for a, b in ivs:
        assert a < b
    for (a1, b1), (a2, b2) in zip(ivs, ivs[1:]):
        assert b1 < a2, "intervals must be disjoint and non-touching"


# R1: add / merging

def test_add_single():
    s = make((1, 5))
    assert list(s) == [(1, 5)]


def test_add_touching_merges():
    assert list(make((1, 3), (3, 5))) == [(1, 5)]
    assert list(make((3, 5), (1, 3))) == [(1, 5)]


def test_add_overlapping_merges():
    assert list(make((1, 4), (3, 6))) == [(1, 6)]


def test_add_disjoint_kept_sorted():
    assert list(make((10, 12), (1, 3), (5, 7))) == [(1, 3), (5, 7), (10, 12)]


def test_add_bridges_many():
    s = make((1, 2), (3, 4), (5, 6), (7, 8), (20, 30))
    s.add(2, 7)
    assert list(s) == [(1, 8), (20, 30)]


def test_add_contained_is_noop():
    s = make((1, 10))
    s.add(3, 5)
    assert list(s) == [(1, 10)]


def test_add_superset_swallows():
    s = make((3, 4), (6, 7))
    s.add(0, 100)
    assert list(s) == [(0, 100)]


def test_add_gap_of_one_does_not_merge():
    assert list(make((1, 3), (4, 6))) == [(1, 3), (4, 6)]


def test_add_negative_numbers():
    assert list(make((-5, -2), (-2, 0))) == [(-5, 0)]


# R2: remove / splitting

def test_remove_splits():
    s = make((1, 10))
    s.remove(4, 6)
    assert list(s) == [(1, 4), (6, 10)]


def test_remove_prefix_and_suffix():
    s = make((1, 10))
    s.remove(0, 3)
    assert list(s) == [(3, 10)]
    s.remove(8, 20)
    assert list(s) == [(3, 8)]


def test_remove_exact():
    s = make((1, 5), (7, 9))
    s.remove(1, 5)
    assert list(s) == [(7, 9)]


def test_remove_across_multiple():
    s = make((1, 3), (5, 7), (9, 11), (13, 15))
    s.remove(2, 10)
    assert list(s) == [(1, 2), (10, 11), (13, 15)]


def test_remove_touching_boundaries_is_noop():
    s = make((5, 10))
    s.remove(0, 5)
    s.remove(10, 15)
    assert list(s) == [(5, 10)]


def test_remove_in_gap_is_noop():
    s = make((1, 3), (7, 9))
    s.remove(4, 6)
    assert list(s) == [(1, 3), (7, 9)]


def test_remove_from_empty():
    s = IntervalSet()
    s.remove(0, 10)
    assert list(s) == []


# R3: empty / inverted ranges

@pytest.mark.parametrize("a,b", [(5, 5), (5, 3), (0, -10)])
def test_empty_or_inverted_add_is_noop(a, b):
    s = make((1, 3))
    s.add(a, b)
    assert list(s) == [(1, 3)]


@pytest.mark.parametrize("a,b", [(2, 2), (3, 1), (10, 0)])
def test_empty_or_inverted_remove_is_noop(a, b):
    s = make((0, 5))
    s.remove(a, b)
    assert list(s) == [(0, 5)]


def test_empty_add_does_not_merge_neighbors():
    s = make((1, 3), (4, 6))
    s.add(3, 3)
    s.add(4, 3)
    assert list(s) == [(1, 3), (4, 6)]


# R4: membership, len, total

def test_contains_half_open():
    s = make((1, 3), (10, 12))
    assert 1 in s and 2 in s
    assert 3 not in s
    assert 0 not in s
    assert 9 not in s and 10 in s and 11 in s and 12 not in s
    assert 100 not in s and -100 not in s


def test_contains_empty():
    assert 0 not in IntervalSet()


def test_len_and_total():
    s = make((1, 3), (5, 10))
    assert len(s) == 2
    assert s.total() == 7
    empty = IntervalSet()
    assert len(empty) == 0
    assert empty.total() == 0


# R5: iteration and equality

def test_iteration_yields_tuples_ascending():
    s = make((7, 8), (1, 2), (4, 5))
    items = list(s)
    assert items == [(1, 2), (4, 5), (7, 8)]
    assert all(type(t) is tuple for t in items)


def test_equality():
    assert make((1, 3), (3, 5)) == make((1, 5))
    assert make((1, 5)) != make((1, 6))
    assert IntervalSet() == IntervalSet()
    assert make((1, 2)) != [(1, 2)]


def test_not_hashable():
    with pytest.raises(TypeError):
        hash(IntervalSet())


def test_constructor_from_iterable():
    assert IntervalSet([(1, 3), (3, 5), (8, 9)]) == make((1, 5), (8, 9))


# R6: set operations

def test_union():
    a = make((1, 3), (10, 12))
    b = make((3, 5), (11, 15), (20, 21))
    assert list(a | b) == [(1, 5), (10, 15), (20, 21)]


def test_intersection():
    a = make((1, 5), (10, 20))
    b = make((3, 12), (15, 16), (19, 25))
    assert list(a & b) == [(3, 5), (10, 12), (15, 16), (19, 20)]


def test_intersection_touching_is_empty():
    assert list(make((1, 3)) & make((3, 5))) == []


def test_difference():
    a = make((0, 10), (20, 30))
    b = make((2, 4), (6, 8), (9, 25))
    assert list(a - b) == [(0, 2), (4, 6), (8, 9), (25, 30)]


def test_ops_with_empty():
    a = make((1, 3))
    e = IntervalSet()
    assert a | e == a and e | a == a
    assert list(a & e) == [] and list(e & a) == []
    assert a - e == a and list(e - a) == []


@pytest.mark.parametrize("op", ["__or__", "__and__", "__sub__"])
def test_ops_return_new_and_do_not_mutate(op):
    a = make((1, 5), (8, 10))
    b = make((3, 9))
    a_before, b_before = list(a), list(b)
    result = getattr(a, op)(b)
    assert isinstance(result, IntervalSet)
    assert result is not a and result is not b
    assert list(a) == a_before and list(b) == b_before
    # Mutating the result must not affect operands.
    result.add(-100, 100)
    result.remove(-100, 100)
    assert list(a) == a_before and list(b) == b_before


def test_ops_with_non_intervalset():
    with pytest.raises(TypeError):
        make((1, 2)) | [(1, 2)]


# R7: gaps

def test_gaps_basic():
    s = make((2, 4), (6, 8))
    assert s.gaps(0, 10) == [(0, 2), (4, 6), (8, 10)]


def test_gaps_bounds_inside_intervals():
    s = make((2, 4), (6, 8))
    assert s.gaps(3, 7) == [(4, 6)]
    assert s.gaps(2, 8) == [(4, 6)]


def test_gaps_fully_covered_and_empty_set():
    assert make((0, 10)).gaps(2, 5) == []
    assert IntervalSet().gaps(1, 4) == [(1, 4)]


def test_gaps_empty_or_inverted_range():
    assert make((0, 10)).gaps(5, 5) == []
    assert IntervalSet().gaps(5, 1) == []


def test_gaps_range_outside_all_intervals():
    s = make((10, 20))
    assert s.gaps(0, 5) == [(0, 5)]
    assert s.gaps(25, 30) == [(25, 30)]
    assert s.gaps(0, 10) == [(0, 10)]
    assert s.gaps(20, 30) == [(20, 30)]


# Randomized cross-check against a brute-force set model

@pytest.mark.parametrize("seed", range(30))
def test_random_against_brute_force(seed):
    rng = random.Random(seed)
    s = IntervalSet()
    model = set()
    for _ in range(300):
        a = rng.randint(-30, 30)
        b = rng.randint(-30, 30)
        if rng.random() < 0.6:
            s.add(a, b)
            model |= set(range(a, b))
        else:
            s.remove(a, b)
            model -= set(range(a, b))
        assert_invariants(s)
        assert list(s) == from_points(model)
        assert len(s) == len(from_points(model))
        assert s.total() == len(model)
    for x in range(-35, 35):
        assert (x in s) == (x in model)
    for _ in range(50):
        lo, hi = rng.randint(-35, 35), rng.randint(-35, 35)
        expected = from_points(set(range(lo, hi)) - model)
        assert s.gaps(lo, hi) == expected


@pytest.mark.parametrize("seed", range(30))
def test_random_set_ops(seed):
    rng = random.Random(1000 + seed)

    def rand_set():
        t = IntervalSet()
        for _ in range(rng.randint(0, 8)):
            a = rng.randint(0, 50)
            t.add(a, a + rng.randint(1, 8))
        return t

    a, b = rand_set(), rand_set()
    pa, pb = to_set(a), to_set(b)
    for result, expected in [(a | b, pa | pb), (a & b, pa & pb), (a - b, pa - pb), (b - a, pb - pa)]:
        assert_invariants(result)
        assert list(result) == from_points(expected)


def test_large_scale_performance():
    s = IntervalSet()
    n = 100_000
    for i in range(n):
        s.add(3 * i, 3 * i + 1)
    assert len(s) == n
    for i in range(0, 3 * n, 7):
        assert (i in s) == (i % 3 == 0)
    s.add(0, 3 * n)
    assert list(s) == [(0, 3 * n)]
