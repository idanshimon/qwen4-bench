import operator
import random

import pytest

from intervals import IntervalSet, _Branch, _Leaf, _LEAF_CAPACITY


def test_empty_set():
    s = IntervalSet()
    assert list(s) == []
    assert len(s) == s.total() == 0
    assert 0 not in s
    assert s == IntervalSet()
    s.remove(-5, 5)
    assert list(s) == []
    assert s.gaps(-5, 5) == [(-5, 5)]


@pytest.mark.parametrize(
    "initial, added, expected",
    [
        ([], (2, 4), [(2, 4)]),
        ([(1, 3)], (3, 5), [(1, 5)]),
        ([(3, 5)], (1, 3), [(1, 5)]),
        ([(1, 4), (6, 8)], (4, 6), [(1, 8)]),
        ([(1, 4), (6, 8), (10, 12)], (2, 11), [(1, 12)]),
        ([(1, 8)], (2, 7), [(1, 8)]),
        ([(1, 8)], (1, 8), [(1, 8)]),
        ([(1, 3), (7, 9)], (4, 6), [(1, 3), (4, 6), (7, 9)]),
        ([(1, 3), (7, 9)], (-3, 11), [(-3, 11)]),
    ],
)
def test_add(initial, added, expected):
    s = IntervalSet(initial)
    s.add(*added)
    assert list(s) == expected
    assert len(s) == len(expected)
    assert s.total() == sum(end - start for start, end in expected)


@pytest.mark.parametrize(
    "initial, removed, expected",
    [
        ([(1, 9)], (3, 6), [(1, 3), (6, 9)]),
        ([(1, 9)], (1, 4), [(4, 9)]),
        ([(1, 9)], (6, 9), [(1, 6)]),
        ([(1, 9)], (0, 1), [(1, 9)]),
        ([(1, 9)], (9, 10), [(1, 9)]),
        ([(1, 9)], (1, 9), []),
        ([(1, 3), (4, 6), (7, 9)], (2, 8), [(1, 2), (8, 9)]),
        ([(1, 3), (7, 9)], (3, 7), [(1, 3), (7, 9)]),
        ([(1, 3), (4, 6), (7, 9)], (3, 7), [(1, 3), (7, 9)]),
        ([(1, 3), (7, 9)], (-1, 10), []),
    ],
)
def test_remove(initial, removed, expected):
    s = IntervalSet(initial)
    s.remove(*removed)
    assert list(s) == expected
    assert len(s) == len(expected)
    assert s.total() == sum(end - start for start, end in expected)


@pytest.mark.parametrize("method", ["add", "remove"])
@pytest.mark.parametrize("bounds", [(3, 3), (7, -2), (9, 9), (20, 18)])
def test_invalid_ranges_do_not_change_set(method, bounds):
    s = IntervalSet([(-2, 4), (7, 9)])
    getattr(s, method)(*bounds)
    assert list(s) == [(-2, 4), (7, 9)]


def test_membership_counts_and_large_integers():
    huge = 10**100
    s = IntervalSet([(2, huge), (-huge, -2), (-1, 0)])
    for value in (-huge, -3, -1, 2, huge - 1):
        assert value in s
    for value in (-huge - 1, -2, 0, 1, huge):
        assert value not in s
    assert len(s) == 3
    assert s.total() == 2 * huge - 3


def test_iteration_and_equality_compare_canonical_contents():
    s = IntervalSet([(8, 10), (-3, 0), (5, 8), (-2, 1)])
    assert list(s) == [(-3, 1), (5, 10)]
    assert s == IntervalSet([(-3, 1), (5, 10)])
    assert s != IntervalSet([(-3, 1), (6, 11)])
    assert s != IntervalSet([(-3, 1)])
    assert s != [(-3, 1), (5, 10)]


def test_set_algebra_and_operand_independence():
    left = IntervalSet([(-4, 1), (3, 9), (12, 15)])
    right = IntervalSet([(-2, 3), (5, 6), (8, 12), (14, 16)])
    left_before, right_before = list(left), list(right)
    union, intersection, difference = left | right, left & right, left - right
    assert list(union) == [(-4, 16)]
    assert list(intersection) == [(-2, 1), (5, 6), (8, 9), (14, 15)]
    assert list(difference) == [(-4, -2), (3, 5), (6, 8), (12, 14)]
    assert list(right - left) == [(1, 3), (9, 12), (15, 16)]

    for result in (union, intersection, difference):
        assert result is not left and result is not right
        result.remove(-100, 100)
        result.add(100, 200)
    assert list(left) == left_before
    assert list(right) == right_before


@pytest.mark.parametrize("op", [operator.or_, operator.and_, operator.sub])
def test_set_operators_with_empty_and_self(op):
    s = IntervalSet([(-2, 3), (5, 6)])
    empty = IntervalSet()
    expected_self = empty if op is operator.sub else s
    expected_right_empty = empty if op is operator.and_ else s
    expected_left_empty = s if op is operator.or_ else empty
    for left, right, expected in [
        (s, s, expected_self),
        (s, empty, expected_right_empty),
        (empty, s, expected_left_empty),
        (empty, empty, empty),
    ]:
        result = op(left, right)
        assert result == expected
        assert result is not left and result is not right


@pytest.mark.parametrize(
    "bounds, expected",
    [
        ((-6, 12), [(-6, -4), (0, 2), (5, 8), (10, 12)]),
        ((-2, 9), [(0, 2), (5, 8)]),
        ((1, 7), [(1, 2), (5, 7)]),
        ((0, 2), [(0, 2)]),
        ((2, 5), []),
        ((5, 5), []),
        ((8, 2), []),
        ((11, 13), [(11, 13)]),
        ((-10, -4), [(-10, -4)]),
    ],
)
def test_gaps(bounds, expected):
    s = IntervalSet([(-4, 0), (2, 5), (8, 10)])
    assert s.gaps(*bounds) == expected
    assert list(s) == [(-4, 0), (2, 5), (8, 10)]


def as_intervals(values):
    result = []
    for x in sorted(values):
        if result and result[-1][1] == x:
            result[-1] = (result[-1][0], x + 1)
        else:
            result.append((x, x + 1))
    return result


@pytest.mark.parametrize("seed", range(5))
def test_randomized_against_builtin_sets(seed):
    rng = random.Random(seed)
    # Start with endpoints spread across multiple tree leaves.
    s = IntervalSet((x, x + 1) for x in range(-100, 100, 3))
    t = IntervalSet((x, x + 1) for x in range(-100, 100, 4))
    a, b = set(range(-100, 100, 3)), set(range(-100, 100, 4))
    for i in range(350):
        target, model = rng.choice([(s, a), (t, b)])
        lo = rng.randint(-110, 110)
        hi = lo + rng.randint(-3, 15)
        if rng.choice([True, False]):
            target.add(lo, hi)
            model.update(range(lo, hi))
        else:
            target.remove(lo, hi)
            model.difference_update(range(lo, hi))
        expected = as_intervals(model)
        assert list(target) == expected
        assert len(target) == len(expected)
        assert target.total() == len(model)
        assert all((x in target) == (x in model) for x in range(-112, 127))
        lo, hi = sorted(rng.sample(range(-112, 127), 2))
        assert target.gaps(lo, hi) == as_intervals(set(range(lo, hi)) - model)
        if i % 10 == 0:
            for op in (operator.or_, operator.and_, operator.sub):
                combined = op(s, t)
                assert list(combined) == as_intervals(op(a, b))
                assert combined.total() == len(op(a, b))


def assert_avl(node):
    if node is None:
        return 0, 0
    if isinstance(node, _Leaf):
        assert 0 < len(node.points) <= _LEAF_CAPACITY
        assert node.last == node.points[-1]
        assert node.size == len(node.points)
        return 1, node.size
    assert isinstance(node, _Branch)
    lh, ls = assert_avl(node.left)
    rh, rs = assert_avl(node.right)
    assert abs(lh - rh) <= 1
    assert node.height == max(lh, rh) + 1
    assert node.size == ls + rs
    assert node.last == node.right.last
    return node.height, node.size


@pytest.mark.parametrize("descending", [False, True])
def test_balanced_tree_after_ordered_inserts_and_bulk_updates(descending):
    points = list(range(0, 12000, 3))
    s = IntervalSet((x, x + 1) for x in (reversed(points) if descending else points))
    assert_avl(s._root)
    assert len(s) == s.total() == len(points)

    s.add(301, 9000)
    expected = [(x, x + 1) for x in points if x < 300 or x > 9000]
    expected.insert(100, (300, 9001))
    assert list(s) == expected
    assert_avl(s._root)

    s.remove(250, 9250)
    assert list(s) == [(x, x + 1) for x in points if x < 250 or x >= 9250]
    assert_avl(s._root)

    s.remove(-1, 12000)
    assert len(s) == s.total() == 0
    assert list(s) == []
