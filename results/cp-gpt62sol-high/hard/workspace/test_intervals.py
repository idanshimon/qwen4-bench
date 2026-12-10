from random import Random

import pytest

from intervals import IntervalSet


def assert_intervals(intervals, expected):
    assert list(intervals) == expected
    assert len(intervals) == len(expected)
    assert intervals.total() == sum(end - start for start, end in expected)


def ranges(values):
    result = []
    for value in sorted(values):
        if result and result[-1][1] == value:
            result[-1] = (result[-1][0], value + 1)
        else:
            result.append((value, value + 1))
    return result


def test_empty_and_inverted_ranges_are_noops():
    intervals = IntervalSet()
    intervals.remove(-10, 10)
    intervals.add(0, 0)
    intervals.add(10, -10)
    assert_intervals(intervals, [])
    assert 0 not in intervals

    intervals.add(-4, 4)
    for start, end in [(-4, -4), (0, 0), (3, -3)]:
        intervals.add(start, end)
        intervals.remove(start, end)
    assert_intervals(intervals, [(-4, 4)])


def test_add_merges_overlaps_and_touching_neighbors():
    intervals = IntervalSet()
    for start, end in [(11, 13), (1, 3), (5, 7), (-5, -3), (1, 2)]:
        intervals.add(start, end)
    assert_intervals(intervals, [(-5, -3), (1, 3), (5, 7), (11, 13)])
    intervals.add(3, 5)
    assert_intervals(intervals, [(-5, -3), (1, 7), (11, 13)])
    intervals.add(-4, 12)
    assert_intervals(intervals, [(-5, 13)])
    intervals.add(-8, -5)
    intervals.add(13, 15)
    assert_intervals(intervals, [(-8, 15)])


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (-8, -5, [(-5, 0), (2, 10), (12, 14)]),
        (0, 2, [(-5, 0), (2, 10), (12, 14)]),
        (14, 20, [(-5, 0), (2, 10), (12, 14)]),
        (-5, 0, [(2, 10), (12, 14)]),
        (2, 5, [(-5, 0), (5, 10), (12, 14)]),
        (8, 10, [(-5, 0), (2, 8), (12, 14)]),
        (4, 7, [(-5, 0), (2, 4), (7, 10), (12, 14)]),
        (-2, 13, [(-5, -2), (13, 14)]),
        (-6, 14, []),
    ],
)
def test_remove_trims_splits_or_deletes(start, end, expected):
    intervals = IntervalSet([(-5, 0), (2, 10), (12, 14)])
    intervals.remove(start, end)
    assert_intervals(intervals, expected)


def test_membership_and_total_with_large_integer_endpoints():
    big = 10**100
    intervals = IntervalSet([(big, big + 2), (-big, 0)])
    assert_intervals(intervals, [(-big, 0), (big, big + 2)])
    for value in (-big, -1, big, big + 1):
        assert value in intervals
    for value in (-big - 1, 0, big - 1, big + 2):
        assert value not in intervals
    intervals.add(0, big)
    intervals.remove(-1, big + 1)
    assert_intervals(intervals, [(-big, -1), (big + 1, big + 2)])


def test_equality_compares_canonical_contents_not_history():
    a = IntervalSet([(2, 5), (10, 12), (0, 2)])
    b = IntervalSet([(0, 12)])
    b.remove(5, 10)
    assert a == b
    assert a != IntervalSet([(0, 4), (9, 12)])
    assert a != IntervalSet([(0, 5)])
    assert a != [(0, 5), (10, 12)]
    assert IntervalSet() == IntervalSet()


def test_set_operators_are_half_open_and_leave_operands_independent():
    left_ranges = [(0, 4), (6, 10), (12, 16), (20, 23)]
    right_ranges = [(2, 3), (4, 6), (8, 13), (14, 15), (16, 20)]
    left, right = IntervalSet(left_ranges), IntervalSet(right_ranges)
    union, intersection, difference = left | right, left & right, left - right

    assert_intervals(union, [(0, 23)])
    assert_intervals(intersection, [(2, 3), (8, 10), (12, 13), (14, 15)])
    assert_intervals(difference, [(0, 2), (3, 4), (6, 8), (13, 14), (15, 16), (20, 23)])
    assert_intervals(right - left, [(4, 6), (10, 12), (16, 20)])
    assert union == right | left
    assert intersection == right & left

    for result in (union, intersection, difference):
        assert result is not left and result is not right
        result.remove(-100, 100)
    assert_intervals(left, left_ranges)
    assert_intervals(right, right_ranges)

    copy = left | IntervalSet()
    left.add(23, 30)
    assert_intervals(copy, left_ranges)


def test_set_operators_with_empty_and_identical_operands():
    empty = IntervalSet()
    nonempty = IntervalSet([(-4, 2), (7, 9)])
    for result in (nonempty | nonempty, nonempty & nonempty, nonempty - empty):
        assert result == nonempty
        assert result is not nonempty
    for result in (nonempty - nonempty, empty - nonempty, empty & nonempty, empty | empty):
        assert result == empty
        assert result is not empty


@pytest.mark.parametrize(
    ("lo", "hi", "expected"),
    [
        (-9, 17, [(-9, -5), (-1, 2), (6, 10), (14, 17)]),
        (-3, 12, [(-1, 2), (6, 10)]),
        (-1, 10, [(-1, 2), (6, 10)]),
        (3, 5, []),
        (6, 10, [(6, 10)]),
        (7, 9, [(7, 9)]),
        (14, 22, [(14, 22)]),
        (-9, -5, [(-9, -5)]),
        (3, 3, []),
        (4, -4, []),
    ],
)
def test_gaps_clip_to_query_bounds(lo, hi, expected):
    intervals = IntervalSet([(-5, -1), (2, 6), (10, 14)])
    assert intervals.gaps(lo, hi) == expected
    assert_intervals(intervals, [(-5, -1), (2, 6), (10, 14)])
    assert IntervalSet().gaps(lo, hi) == ([(lo, hi)] if lo < hi else [])


def test_updates_and_queries_across_many_blocks_match_integer_set():
    rng = Random(104)
    starts = list(range(-600, 600, 4))
    rng.shuffle(starts)
    intervals = IntervalSet((start, start + 2) for start in starts)
    model = {value for start in starts for value in (start, start + 1)}
    assert_intervals(intervals, ranges(model))

    for step in range(550):
        start = rng.randrange(-620, 620)
        end = start + rng.randrange(-3, 11)
        if step == 200:
            start, end = -350, 350
        if step == 201:
            start, end = -390, 390
        if step % 2:
            intervals.add(start, end)
            model.update(range(start, end))
        else:
            intervals.remove(start, end)
            model.difference_update(range(start, end))

        assert_intervals(intervals, ranges(model))
        for value in (start - 1, start, end - 1, end, rng.randrange(-620, 620)):
            assert (value in intervals) == (value in model)
        lo = rng.randrange(-620, 620)
        hi = lo + rng.randrange(100)
        assert intervals.gaps(lo, hi) == ranges(set(range(lo, hi)) - model)


def test_operator_results_remain_editable_across_many_blocks():
    left = IntervalSet((start, start + 4) for start in range(0, 1600, 8))
    right = IntervalSet((start, start + 2) for start in range(3, 1600, 8))
    a = {value for start, end in left for value in range(start, end)}
    b = {value for start, end in right for value in range(start, end)}
    for result, expected in [(left | right, a | b), (left & right, a & b), (left - right, a - b)]:
        assert_intervals(result, ranges(expected))
        result.remove(220, 1380)
        result.add(1330, 1470)
        expected.difference_update(range(220, 1380))
        expected.update(range(1330, 1470))
        assert_intervals(result, ranges(expected))
    assert_intervals(left, ranges(a))
    assert_intervals(right, ranges(b))
