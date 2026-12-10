import random

import pytest

from intervals import IntervalSet


def make(*pairs):
    s = IntervalSet()
    for a, b in pairs:
        s.add(a, b)
    return s


def to_set(s):
    out = set()
    for a, b in s:
        out.update(range(a, b))
    return out


def assert_invariants(s):
    pairs = list(s)
    for a, b in pairs:
        assert a < b
    for (a1, b1), (a2, b2) in zip(pairs, pairs[1:]):
        assert b1 < a2  # disjoint and not touching


# R1 -------------------------------------------------------------------------

def test_add_single():
    assert list(make((1, 5))) == [(1, 5)]


def test_add_touching_merges():
    assert list(make((1, 3), (3, 5))) == [(1, 5)]
    assert list(make((3, 5), (1, 3))) == [(1, 5)]


def test_add_overlapping_merges():
    assert list(make((1, 4), (2, 6))) == [(1, 6)]


def test_add_disjoint_stays_separate():
    assert list(make((5, 7), (1, 3))) == [(1, 3), (5, 7)]


def test_add_bridges_many():
    s = make((1, 2), (4, 5), (7, 8), (10, 11))
    s.add(2, 10)
    assert list(s) == [(1, 11)]


def test_add_contained_is_noop():
    s = make((1, 10))
    s.add(3, 5)
    assert list(s) == [(1, 10)]


def test_add_superset_replaces():
    s = make((3, 5), (6, 7))
    s.add(0, 20)
    assert list(s) == [(0, 20)]


def test_add_negative():
    assert list(make((-5, -1), (-1, 2))) == [(-5, 2)]


# R2 -------------------------------------------------------------------------

def test_remove_splits():
    s = make((1, 10))
    s.remove(4, 6)
    assert list(s) == [(1, 4), (6, 10)]


def test_remove_trims_edges():
    s = make((1, 10))
    s.remove(0, 3)
    assert list(s) == [(3, 10)]
    s.remove(8, 20)
    assert list(s) == [(3, 8)]


def test_remove_whole_and_across():
    s = make((1, 3), (5, 7), (9, 12))
    s.remove(2, 10)
    assert list(s) == [(1, 2), (10, 12)]


def test_remove_exact_interval():
    s = make((1, 3), (5, 7))
    s.remove(1, 3)
    assert list(s) == [(5, 7)]


def test_remove_touching_does_nothing():
    s = make((1, 3), (5, 7))
    s.remove(3, 5)
    assert list(s) == [(1, 3), (5, 7)]


def test_remove_from_empty():
    s = IntervalSet()
    s.remove(0, 10)
    assert list(s) == []


# R3 -------------------------------------------------------------------------

@pytest.mark.parametrize("a,b", [(5, 5), (5, 3), (0, -1)])
def test_empty_or_inverted_add_noop(a, b):
    s = make((1, 2))
    s.add(a, b)
    assert list(s) == [(1, 2)]


@pytest.mark.parametrize("a,b", [(5, 5), (8, 2), (6, 4)])
def test_empty_or_inverted_remove_noop(a, b):
    s = make((0, 10))
    s.remove(a, b)
    assert list(s) == [(0, 10)]


# R4 -------------------------------------------------------------------------

def test_contains_half_open():
    s = make((1, 3), (5, 7))
    assert 1 in s and 2 in s
    assert 3 not in s and 4 not in s
    assert 5 in s and 6 in s and 7 not in s
    assert 0 not in s and 100 not in s and -100 not in s


def test_contains_empty():
    assert 0 not in IntervalSet()


def test_len_and_total():
    s = make((1, 3), (5, 10))
    assert len(s) == 2
    assert s.total() == 7
    e = IntervalSet()
    assert len(e) == 0 and e.total() == 0


# R5 -------------------------------------------------------------------------

def test_iteration_yields_sorted_tuples():
    s = make((10, 12), (0, 2), (5, 6))
    items = list(s)
    assert items == [(0, 2), (5, 6), (10, 12)]
    assert all(isinstance(t, tuple) for t in items)


def test_equality():
    assert make((1, 3), (3, 5)) == make((1, 5))
    assert make((1, 3)) != make((1, 4))
    assert IntervalSet() == IntervalSet()
    assert make((1, 2)) != [(1, 2)]


# R6 -------------------------------------------------------------------------

def test_union():
    a = make((1, 3), (8, 10))
    b = make((3, 5), (12, 14))
    assert list(a | b) == [(1, 5), (8, 10), (12, 14)]


def test_intersection():
    a = make((0, 5), (10, 20))
    b = make((3, 12), (15, 16), (19, 30))
    assert list(a & b) == [(3, 5), (10, 12), (15, 16), (19, 20)]
    assert list(make((1, 3)) & make((3, 5))) == []


def test_difference():
    a = make((0, 10), (20, 30))
    b = make((2, 3), (5, 22), (25, 26))
    assert list(a - b) == [(0, 2), (3, 5), (22, 25), (26, 30)]
    assert list(a - IntervalSet()) == list(a)
    assert list(IntervalSet() - a) == []


def test_set_ops_do_not_mutate_and_return_new():
    a = make((0, 5), (10, 15))
    b = make((3, 12))
    a_before, b_before = list(a), list(b)
    for r in (a | b, a & b, a - b):
        assert isinstance(r, IntervalSet)
        assert r is not a and r is not b
    assert list(a) == a_before and list(b) == b_before
    u = a | IntervalSet()
    u.add(100, 200)
    assert list(a) == a_before


# R7 -------------------------------------------------------------------------

def test_gaps():
    s = make((2, 4), (6, 8))
    assert s.gaps(0, 10) == [(0, 2), (4, 6), (8, 10)]
    assert s.gaps(3, 7) == [(4, 6)]
    assert s.gaps(2, 4) == []
    assert s.gaps(4, 6) == [(4, 6)]
    assert IntervalSet().gaps(0, 5) == [(0, 5)]
    assert s.gaps(5, 5) == []
    assert s.gaps(9, 3) == []


# Property-based fuzz against a plain Python set ------------------------------

@pytest.mark.parametrize("seed", range(30))
def test_random_against_model(seed):
    rng = random.Random(seed)
    s, model = IntervalSet(), set()
    for _ in range(200):
        a, b = rng.randint(-30, 30), rng.randint(-30, 30)
        if rng.random() < 0.6:
            s.add(a, b)
            model.update(range(a, b))
        else:
            s.remove(a, b)
            model.difference_update(range(a, b))
        assert_invariants(s)
        assert to_set(s) == model
        assert s.total() == len(model)
        x = rng.randint(-35, 35)
        assert (x in s) == (x in model)
        lo, hi = rng.randint(-35, 35), rng.randint(-35, 35)
        gap_pts = set()
        for g0, g1 in s.gaps(lo, hi):
            assert lo <= g0 < g1 <= hi
            gap_pts.update(range(g0, g1))
        assert gap_pts == set(range(lo, hi)) - model


@pytest.mark.parametrize("seed", range(30))
def test_random_set_ops(seed):
    rng = random.Random(1000 + seed)

    def rand_set():
        s = IntervalSet()
        for _ in range(rng.randint(0, 8)):
            a = rng.randint(-20, 20)
            s.add(a, a + rng.randint(1, 8))
        return s

    a, b = rand_set(), rand_set()
    sa, sb = to_set(a), to_set(b)
    for r, expected in ((a | b, sa | sb), (a & b, sa & sb), (a - b, sa - sb)):
        assert_invariants(r)
        assert to_set(r) == expected
    assert to_set(a) == sa and to_set(b) == sb


def test_large_scale_performance():
    s = IntervalSet()
    n = 100_000
    for i in range(n):
        s.add(2 * i, 2 * i + 1)
    assert len(s) == n
    for i in range(0, 2 * n, 2):
        assert i in s and i + 1 not in s
    s.add(0, 2 * n)
    assert list(s) == [(0, 2 * n)]
