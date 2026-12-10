import random
import pytest
from intervals import IntervalSet


def mk(*iv):
    return IntervalSet(iv)


def test_add_merge_touch():
    s = mk((1, 3), (3, 5))
    assert list(s) == [(1, 5)]


def test_add_disjoint_sorted():
    s = mk((10, 12), (1, 3), (5, 6))
    assert list(s) == [(1, 3), (5, 6), (10, 12)]
    assert len(s) == 3 and s.total() == 5


def test_add_spanning():
    s = mk((1, 2), (4, 5), (7, 8))
    s.add(0, 10)
    assert list(s) == [(0, 10)]
    s.add(3, 4)
    assert list(s) == [(0, 10)]


def test_remove_split_and_edges():
    s = mk((0, 10))
    s.remove(3, 5)
    assert list(s) == [(0, 3), (5, 10)]
    s.remove(0, 1)
    s.remove(9, 20)
    assert list(s) == [(1, 3), (5, 9)]
    s.remove(3, 5)
    assert list(s) == [(1, 3), (5, 9)]
    s.remove(-5, 50)
    assert list(s) == [] and len(s) == 0


def test_noop_ranges():
    s = mk((1, 5))
    s.add(5, 5); s.add(7, 3); s.remove(3, 3); s.remove(4, 2)
    assert list(s) == [(1, 5)]


def test_contains():
    s = mk((1, 3), (5, 6))
    assert [x in s for x in range(8)] == [0, 1, 1, 0, 0, 1, 0, 0]


def test_eq():
    assert mk((1, 3), (3, 4)) == mk((1, 4))
    assert mk((1, 3)) != mk((1, 4))


def test_set_ops_new_objects():
    a, b = mk((0, 5), (10, 15)), mk((3, 12))
    a0, b0 = list(a), list(b)
    assert list(a | b) == [(0, 15)]
    assert list(a & b) == [(3, 5), (10, 12)]
    assert list(a - b) == [(0, 3), (12, 15)]
    assert list(a) == a0 and list(b) == b0
    u = a | b
    assert u is not a and u is not b


def test_gaps():
    s = mk((2, 4), (6, 8))
    assert s.gaps(0, 10) == [(0, 2), (4, 6), (8, 10)]
    assert s.gaps(3, 7) == [(4, 6)]
    assert s.gaps(2, 4) == []
    assert s.gaps(5, 5) == []
    assert IntervalSet().gaps(1, 3) == [(1, 3)]


def to_set(s):
    return {x for a, b in s for x in range(a, b)}


def test_random_against_model():
    rng = random.Random(0)
    for _ in range(200):
        s, model = IntervalSet(), set()
        for _ in range(30):
            a, b = rng.randint(0, 50), rng.randint(0, 50)
            if rng.random() < 0.6:
                s.add(a, b); model |= set(range(a, b))
            else:
                s.remove(a, b); model -= set(range(a, b))
            assert to_set(s) == model
            ivs = list(s)
            for (a1, b1), (a2, b2) in zip(ivs, ivs[1:]):
                assert b1 < a2
            assert s.total() == len(model)
        t = IntervalSet()
        for _ in range(5):
            a = rng.randint(0, 50); t.add(a, a + rng.randint(0, 10))
        tm = to_set(t)
        assert to_set(s | t) == model | tm
        assert to_set(s & t) == model & tm
        assert to_set(s - t) == model - tm
        assert to_set(IntervalSet(s.gaps(0, 60))) == set(range(60)) - model
