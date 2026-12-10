import random
import pytest
from intervals import IntervalSet


def S(*iv):
    return IntervalSet(iv)


def test_add_merge_touching():
    s = S((1, 3), (3, 5))
    assert list(s) == [(1, 5)]


def test_add_disjoint_sorted():
    s = S((10, 12), (1, 3), (5, 6))
    assert list(s) == [(1, 3), (5, 6), (10, 12)]
    assert len(s) == 3 and s.total() == 5


def test_add_spanning_many():
    s = S((1, 2), (4, 5), (7, 8))
    s.add(0, 10)
    assert list(s) == [(0, 10)]


def test_add_contained():
    s = S((0, 10)); s.add(2, 3)
    assert list(s) == [(0, 10)]


def test_noop_ranges():
    s = S((1, 5))
    s.add(5, 5); s.add(7, 3); s.remove(3, 3); s.remove(4, 2)
    assert list(s) == [(1, 5)]


def test_remove_split():
    s = S((0, 10)); s.remove(3, 5)
    assert list(s) == [(0, 3), (5, 10)]


def test_remove_edges_and_multi():
    s = S((0, 5), (6, 10), (12, 15))
    s.remove(3, 13)
    assert list(s) == [(0, 3), (13, 15)]
    s.remove(15, 20); s.remove(-5, 0)
    assert list(s) == [(0, 3), (13, 15)]
    s.remove(-100, 100)
    assert list(s) == [] and len(s) == 0


def test_contains():
    s = S((1, 3), (5, 7))
    assert 1 in s and 2 in s and 3 not in s and 0 not in s
    assert 5 in s and 7 not in s and 4 not in s
    assert 0 not in IntervalSet()


def test_eq():
    assert S((1, 3), (3, 4)) == S((1, 4))
    assert S((1, 3)) != S((1, 4))


def test_set_ops_new_and_correct():
    a = S((0, 5), (10, 15)); b = S((3, 12))
    ac, bc = list(a), list(b)
    assert list(a | b) == [(0, 15)]
    assert list(a & b) == [(3, 5), (10, 12)]
    assert list(a - b) == [(0, 3), (12, 15)]
    assert list(b - a) == [(5, 10)]
    assert list(a) == ac and list(b) == bc
    u = a | b; u.add(100, 101)
    assert list(a) == ac


def test_gaps():
    s = S((2, 4), (6, 8))
    assert s.gaps(0, 10) == [(0, 2), (4, 6), (8, 10)]
    assert s.gaps(3, 7) == [(4, 6)]
    assert s.gaps(2, 4) == []
    assert s.gaps(5, 5) == []
    assert IntervalSet().gaps(1, 3) == [(1, 3)]


def test_negative():
    s = S((-5, -1)); s.add(-1, 2)
    assert list(s) == [(-5, 2)] and -5 in s and 2 not in s


@pytest.mark.parametrize("seed", range(20))
def test_random_vs_model(seed):
    rng = random.Random(seed)
    s, model = IntervalSet(), set()
    t, tm = IntervalSet(), set()
    for _ in range(200):
        a, b = rng.randint(-20, 40), rng.randint(-20, 40)
        op = rng.random()
        if op < 0.4:
            s.add(a, b); model |= set(range(a, b))
        elif op < 0.7:
            s.remove(a, b); model -= set(range(a, b))
        else:
            t.add(a, b); tm |= set(range(a, b))
        ivs = list(s)
        assert all(ivs[i][1] < ivs[i + 1][0] for i in range(len(ivs) - 1))
        assert all(x < y for x, y in ivs)
        assert s.total() == len(model)
        for x in range(-25, 45):
            assert (x in s) == (x in model)

    def pts(iset):
        return {x for a, b in iset for x in range(a, b)}

    assert pts(s | t) == model | tm
    assert pts(s & t) == model & tm
    assert pts(s - t) == model - tm
    assert pts(IntervalSet(s.gaps(-10, 30))) == set(range(-10, 30)) - model
