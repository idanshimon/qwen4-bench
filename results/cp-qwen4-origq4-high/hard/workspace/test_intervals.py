import random

import pytest

from intervals import IntervalSet


# ---------- construction ----------

def test_empty():
    s = IntervalSet()
    assert len(s) == 0
    assert s.total() == 0
    assert list(s) == []


def test_build_from_iterable_merges():
    s = IntervalSet([(5, 8), (1, 3), (3, 5), (10, 11)])
    assert list(s) == [(1, 8), (10, 11)]


def test_build_ignores_empty_and_inverted():
    s = IntervalSet([(1, 3), (5, 5), (9, 2), (3, 6)])
    assert list(s) == [(1, 6)]


# ---------- R1: add ----------

def test_add_basic():
    s = IntervalSet()
    s.add(1, 3)
    assert list(s) == [(1, 3)]


def test_add_overlap_merges():
    s = IntervalSet([(1, 3)])
    s.add(2, 5)
    assert list(s) == [(1, 5)]


def test_add_touching_merges():
    s = IntervalSet([(1, 3)])
    s.add(3, 5)
    assert list(s) == [(1, 5)]


def test_add_disjoint_keeps_separate():
    s = IntervalSet([(1, 3)])
    s.add(5, 7)
    assert list(s) == [(1, 3), (5, 7)]


def test_add_covers_everything_between():
    s = IntervalSet([(0, 2), (5, 7), (10, 12)])
    s.add(1, 11)
    assert list(s) == [(0, 12)]


def test_add_inside_existing():
    s = IntervalSet([(0, 10)])
    s.add(3, 5)
    assert list(s) == [(0, 10)]


def test_add_adjacent_to_multiple():
    s = IntervalSet([(0, 1), (3, 4), (6, 7)])
    s.add(1, 6)
    assert list(s) == [(0, 7)]


# ---------- R3: no-ops ----------

@pytest.mark.parametrize("start,end", [(0, 0), (5, 2), (-3, -5)])
def test_add_noop_on_empty_or_inverted(start, end):
    s = IntervalSet([(1, 3)])
    s.add(start, end)
    assert list(s) == [(1, 3)]


@pytest.mark.parametrize("start,end", [(0, 0), (5, 2), (-3, -5)])
def test_remove_noop_on_empty_or_inverted(start, end):
    s = IntervalSet([(1, 3), (5, 7)])
    s.remove(start, end)
    assert list(s) == [(1, 3), (5, 7)]


# ---------- R2: remove ----------

def test_remove_exact():
    s = IntervalSet([(1, 3), (5, 7)])
    s.remove(5, 7)
    assert list(s) == [(1, 3)]


def test_remove_split():
    s = IntervalSet([(1, 10)])
    s.remove(4, 6)
    assert list(s) == [(1, 4), (6, 10)]


def test_remove_left_edge():
    s = IntervalSet([(1, 10)])
    s.remove(0, 3)
    assert list(s) == [(3, 10)]


def test_remove_right_edge():
    s = IntervalSet([(1, 10)])
    s.remove(7, 20)
    assert list(s) == [(1, 7)]


def test_remove_entire():
    s = IntervalSet([(1, 10)])
    s.remove(0, 20)
    assert list(s) == []


def test_remove_touching_no_split():
    s = IntervalSet([(1, 3), (5, 7)])
    s.remove(3, 5)
    assert list(s) == [(1, 3), (5, 7)]


def test_remove_hole_across_many():
    s = IntervalSet([(0, 4), (6, 8), (10, 14)])
    s.remove(3, 11)
    assert list(s) == [(0, 3), (11, 14)]


def test_remove_outside():
    s = IntervalSet([(1, 3)])
    s.remove(10, 12)
    assert list(s) == [(1, 3)]


def test_remove_inside():
    s = IntervalSet([(0, 10)])
    s.remove(3, 5)
    assert list(s) == [(0, 3), (5, 10)]


# ---------- R4: membership, len, total ----------

def test_contains():
    s = IntervalSet([(1, 4), (6, 8)])
    for x in [1, 2, 3, 6, 7]:
        assert x in s
    for x in [0, 4, 5, 8, 100, -1]:
        assert x not in s


def test_len_is_interval_count():
    s = IntervalSet()
    s.add(0, 1)
    s.add(2, 3)
    s.add(4, 5)
    assert len(s) == 3


def test_total():
    s = IntervalSet([(1, 4), (6, 10)])
    assert s.total() == 3 + 4


def test_total_empty():
    assert IntervalSet().total() == 0


# ---------- R5: iteration, equality ----------

def test_iter_ascending():
    s = IntervalSet([(5, 7), (1, 3), (9, 10)])
    assert list(s) == [(1, 3), (5, 7), (9, 10)]


def test_equality():
    a = IntervalSet([(1, 3), (5, 7)])
    b = IntervalSet([(1, 3), (5, 7)])
    c = IntervalSet([(1, 3), (5, 8)])
    assert a == b
    assert not (a == c)
    assert a != c


def test_equality_other_types():
    assert IntervalSet() != 42
    assert not (IntervalSet() == "x")


# ---------- R6: set algebra ----------

def test_union():
    a = IntervalSet([(1, 3), (6, 8)])
    b = IntervalSet([(2, 5)])
    u = a | b
    assert list(u) == [(1, 5), (6, 8)]
    # originals unchanged
    assert list(a) == [(1, 3), (6, 8)]
    assert list(b) == [(2, 5)]


def test_union_touching_merges():
    a = IntervalSet([(1, 3)])
    b = IntervalSet([(3, 5)])
    assert list(a | b) == [(1, 5)]


def test_union_disjoint():
    a = IntervalSet([(1, 3)])
    b = IntervalSet([(5, 7)])
    assert list(a | b) == [(1, 3), (5, 7)]


def test_intersection():
    a = IntervalSet([(1, 5), (8, 12)])
    b = IntervalSet([(3, 9)])
    i = a & b
    assert list(i) == [(3, 5), (8, 9)]
    assert list(a) == [(1, 5), (8, 12)]
    assert list(b) == [(3, 9)]


def test_intersection_empty():
    a = IntervalSet([(1, 3)])
    b = IntervalSet([(4, 6)])
    assert list(a & b) == []
    assert len(a & b) == 0


def test_intersection_touching_is_empty():
    a = IntervalSet([(1, 3)])
    b = IntervalSet([(3, 5)])
    assert list(a & b) == []


def test_difference():
    a = IntervalSet([(1, 10)])
    b = IntervalSet([(4, 6)])
    d = a - b
    assert list(d) == [(1, 4), (6, 10)]
    assert list(a) == [(1, 10)]
    assert list(b) == [(4, 6)]


def test_difference_left():
    a = IntervalSet([(1, 10)])
    b = IntervalSet([(0, 3)])
    assert list(a - b) == [(3, 10)]


def test_difference_right():
    a = IntervalSet([(1, 10)])
    b = IntervalSet([(8, 20)])
    assert list(a - b) == [(1, 8)]


def test_difference_no_overlap():
    a = IntervalSet([(1, 3)])
    assert list(a - IntervalSet([(5, 7)])) == [(1, 3)]


def test_difference_multiple_holes():
    a = IntervalSet([(0, 20)])
    b = IntervalSet([(2, 4), (6, 8), (12, 14)])
    assert list(a - b) == [(0, 2), (4, 6), (8, 12), (14, 20)]


def test_difference_subtracts_whole():
    a = IntervalSet([(1, 3), (5, 7)])
    b = IntervalSet([(0, 100)])
    assert list(a - b) == []


def test_operators_return_new_objects():
    a = IntervalSet([(1, 3)])
    b = IntervalSet([(2, 4)])
    u = a.union(b)
    i = a.intersection(b)
    d = a.difference(b)
    assert u is not a and u is not b
    assert i is not a and i is not b
    assert d is not a and d is not b


# ---------- R7: gaps ----------

def test_gaps_basic():
    s = IntervalSet([(2, 4), (6, 8)])
    assert s.gaps(0, 10) == [(0, 2), (4, 6), (8, 10)]


def test_gaps_inside_intervals():
    s = IntervalSet([(0, 10)])
    assert s.gaps(1, 20) == [(10, 20)]


def test_gaps_full_coverage():
    s = IntervalSet([(0, 10)])
    assert s.gaps(0, 10) == []


def test_gaps_empty_set():
    assert IntervalSet().gaps(1, 5) == [(1, 5)]


def test_gaps_inverted_range():
    assert IntervalSet([(1, 3)]).gaps(5, 2) == []


def test_gaps_outside():
    s = IntervalSet([(5, 7)])
    assert s.gaps(0, 3) == [(0, 3)]


def test_gaps_partial_start():
    s = IntervalSet([(3, 5)])
    assert s.gaps(0, 8) == [(0, 3), (5, 8)]


# ---------- randomized cross-checks against brute force ----------

def _brute_force_contains(xs, x):
    return any(s <= x < e for s, e in xs)


@pytest.mark.parametrize("seed", range(30))
def test_randomized(seed):
    rng = random.Random(seed)
    universe = range(0, 40)
    model = set()
    s = IntervalSet()
    for _ in range(60):
        op = rng.choice(["add", "remove", "check", "union", "diff"])
        lo = rng.randrange(0, 39)
        hi = lo + rng.randrange(1, 10)
        if op == "add":
            s.add(lo, hi)
            model |= set(range(lo, hi))
        elif op == "remove":
            s.remove(lo, hi)
            model -= set(range(lo, hi))
        elif op == "check":
            x = rng.randrange(0, 40)
            assert (x in s) == (x in model), f"contains {x}"
        elif op == "union":
            t_lo = rng.randrange(0, 39)
            t_hi = t_lo + rng.randrange(1, 10)
            t = IntervalSet([(t_lo, t_hi)])
            s = s | t
            model |= set(range(t_lo, t_hi))
        else:
            t_lo = rng.randrange(0, 39)
            t_hi = t_lo + rng.randrange(1, 10)
            t = IntervalSet([(t_lo, t_hi)])
            s = s - t
            model -= set(range(t_lo, t_hi))

    # structural invariants
    intervals = list(s)
    assert len(s) == len(intervals)
    for idx, (a, b) in enumerate(intervals):
        assert a < b
        if idx:
            assert intervals[idx - 1][1] < a  # disjoint and NOT touching
    assert s.total() == sum(b - a for a, b in intervals) == len(model)
    assert all(x in s for x in model)
    assert all(x not in s for x in universe if x not in model)
    assert s.gaps(0, 40) == _expected_gaps(model, 0, 40)


def _expected_gaps(model, lo, hi):
    gaps = []
    for x in range(lo, hi):
        if x not in model:
            if gaps and gaps[-1][1] == x:
                gaps[-1][1] = x + 1
            else:
                gaps.append([x, x + 1])
    return [tuple(g) for g in gaps]


def test_negative_numbers():
    s = IntervalSet()
    s.add(-10, -5)
    s.add(-5, -2)
    assert list(s) == [(-10, -2)]
    assert -10 in s
    assert -2 not in s
    assert s.gaps(-15, 0) == [(-15, -10), (-2, 0)]


def test_clear():
    s = IntervalSet([(1, 3), (5, 7)])
    s.clear()
    assert len(s) == 0
    assert s.total() == 0
    assert 1 not in s