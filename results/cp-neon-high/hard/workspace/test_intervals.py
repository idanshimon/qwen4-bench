"""Thorough pytest suite for IntervalSet."""

from __future__ import annotations

import random
import time

import pytest

import intervals as mod
from intervals import IntervalSet, _Internal, _Leaf


def assert_valid_tree(s: IntervalSet) -> None:
    """Verify all B+ tree structural and interval invariants."""
    root = s._root
    min_leaf = mod._MIN_LEAF
    max_leaf = mod._MAX_LEAF
    min_int = mod._MIN_INTERNAL
    max_int = mod._MAX_INTERNAL

    all_intervals: list[tuple[int, int]] = []

    def check(node: _Leaf | _Internal, is_root: bool) -> tuple[int, int, int, int | None]:
        # Returns (height, count, total, min_key)
        if node.is_leaf:
            assert isinstance(node, _Leaf)
            assert node.height == 0
            assert len(node.starts) == len(node.ends)
            n = len(node.starts)
            if is_root:
                assert 0 <= n <= max_leaf
            else:
                assert min_leaf <= n <= max_leaf
            tot = 0
            for st, en in zip(node.starts, node.ends):
                assert st < en
                tot += en - st
                all_intervals.append((st, en))
            assert node.total == tot
            assert node.count == n
            return 0, n, tot, (node.starts[0] if n > 0 else None)

        assert isinstance(node, _Internal)
        m = len(node.children)
        assert len(node.keys) == m - 1
        if is_root:
            assert 2 <= m <= max_int
        else:
            assert min_int <= m <= max_int

        child_heights: set[int] = set()
        sum_count = 0
        sum_total = 0
        child_mins: list[int] = []
        for child in node.children:
            h, c, t, mk = check(child, is_root=False)
            assert mk is not None
            child_heights.add(h)
            sum_count += c
            sum_total += t
            child_mins.append(mk)

        assert len(child_heights) == 1
        h = child_heights.pop()
        assert node.height == h + 1
        assert node.min_key == child_mins[0]
        assert node.keys == child_mins[1:]
        assert node.count == sum_count
        assert node.total == sum_total
        return node.height, sum_count, sum_total, node.min_key

    _, total_count, total_len, _ = check(root, is_root=True)
    assert len(s) == total_count
    assert s.total() == total_len
    assert list(s) == all_intervals
    for i in range(1, len(all_intervals)):
        assert all_intervals[i - 1][1] < all_intervals[i][0], (
            f"Intervals not strictly disjoint/non-touching: "
            f"{all_intervals[i - 1]} and {all_intervals[i]}"
        )


def ref_intervals(pts: set[int]) -> list[tuple[int, int]]:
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


def ref_gaps(pts: set[int], lo: int, hi: int) -> list[tuple[int, int]]:
    if hi <= lo:
        return []
    uncovered = {x for x in range(lo, hi) if x not in pts}
    return ref_intervals(uncovered)


# ---------------------------------------------------------------------------
# R1: add & merging
# ---------------------------------------------------------------------------


class TestAdd:
    def test_add_single_and_disjoint(self) -> None:
        s = IntervalSet()
        s.add(10, 20)
        s.add(1, 5)
        s.add(30, 35)
        assert list(s) == [(1, 5), (10, 20), (30, 35)]
        assert len(s) == 3
        assert s.total() == 19
        assert_valid_tree(s)

    def test_add_touching_merges(self) -> None:
        s = IntervalSet()
        s.add(1, 3)
        s.add(3, 5)
        assert list(s) == [(1, 5)]
        s.add(-2, 1)
        assert list(s) == [(-2, 5)]
        assert len(s) == 1
        assert s.total() == 7
        assert_valid_tree(s)

    def test_add_bridging_multiple_intervals(self) -> None:
        s = IntervalSet([(1, 3), (5, 7), (9, 11), (15, 20)])
        s.add(3, 9)
        assert list(s) == [(1, 11), (15, 20)]
        s.add(0, 25)
        assert list(s) == [(0, 25)]
        assert_valid_tree(s)

    def test_add_overlapping_left_right_subset_superset(self) -> None:
        s = IntervalSet([(10, 20)])
        # Subset (no change)
        s.add(12, 18)
        s.add(10, 20)
        assert list(s) == [(10, 20)]
        # Extend left
        s.add(5, 12)
        assert list(s) == [(5, 20)]
        # Extend right
        s.add(18, 25)
        assert list(s) == [(5, 25)]
        # Superset
        s.add(0, 30)
        assert list(s) == [(0, 30)]
        assert_valid_tree(s)

    def test_add_negative_and_large_integers(self) -> None:
        s = IntervalSet()
        big = 10**18
        s.add(-big, -big + 10)
        s.add(big - 5, big)
        assert (-big) in s
        assert (-big + 9) in s
        assert (-big + 10) not in s
        assert (big - 1) in s
        assert big not in s
        assert s.total() == 15
        s.add(-big + 10, big - 5)
        assert list(s) == [(-big, big)]
        assert s.total() == 2 * big
        assert_valid_tree(s)


# ---------------------------------------------------------------------------
# R2: remove & splitting
# ---------------------------------------------------------------------------


class TestRemove:
    def test_remove_from_empty(self) -> None:
        s = IntervalSet()
        s.remove(0, 10)
        assert list(s) == []
        assert len(s) == 0
        assert s.total() == 0

    def test_remove_split_single_interval(self) -> None:
        s = IntervalSet([(0, 10)])
        s.remove(3, 7)
        assert list(s) == [(0, 3), (7, 10)]
        assert len(s) == 2
        assert s.total() == 6
        assert_valid_tree(s)

    def test_remove_trim_left_and_right(self) -> None:
        s = IntervalSet([(0, 10)])
        s.remove(0, 3)
        assert list(s) == [(3, 10)]
        s.remove(7, 10)
        assert list(s) == [(3, 7)]
        s.remove(-5, 4)
        assert list(s) == [(4, 7)]
        s.remove(6, 100)
        assert list(s) == [(4, 6)]
        assert_valid_tree(s)

    def test_remove_exact_and_superset(self) -> None:
        s = IntervalSet([(1, 5), (10, 15), (20, 25)])
        s.remove(10, 15)
        assert list(s) == [(1, 5), (20, 25)]
        s.remove(0, 30)
        assert list(s) == []
        assert len(s) == 0
        assert s.total() == 0
        assert_valid_tree(s)

    def test_remove_touching_is_noop(self) -> None:
        s = IntervalSet([(10, 20)])
        s.remove(0, 10)
        s.remove(20, 30)
        assert list(s) == [(10, 20)]
        assert_valid_tree(s)

    def test_remove_in_gap_is_noop(self) -> None:
        s = IntervalSet([(1, 5), (20, 25)])
        s.remove(5, 20)
        assert list(s) == [(1, 5), (20, 25)]
        s.remove(7, 15)
        assert list(s) == [(1, 5), (20, 25)]
        assert_valid_tree(s)

    def test_remove_spanning_multiple_with_remnants(self) -> None:
        s = IntervalSet([(1, 5), (10, 15), (20, 25), (30, 35)])
        s.remove(3, 32)
        assert list(s) == [(1, 3), (32, 35)]
        assert s.total() == 5
        assert_valid_tree(s)


# ---------------------------------------------------------------------------
# R3: empty and inverted ranges
# ---------------------------------------------------------------------------


class TestEmptyAndInverted:
    @pytest.mark.parametrize("start,end", [(5, 5), (10, 5), (0, 0), (-3, -10)])
    def test_add_remove_gaps_noop(self, start: int, end: int) -> None:
        s = IntervalSet([(1, 10)])
        s.add(start, end)
        assert list(s) == [(1, 10)]
        s.remove(start, end)
        assert list(s) == [(1, 10)]
        assert s.gaps(start, end) == []
        assert_valid_tree(s)


# ---------------------------------------------------------------------------
# R4: membership, len, total
# ---------------------------------------------------------------------------


class TestMembershipAndMetrics:
    def test_contains_boundaries(self) -> None:
        s = IntervalSet([(1, 4), (10, 11)])
        for x in (-5, 0, 4, 5, 9, 11, 12):
            assert x not in s
        for x in (1, 2, 3, 10):
            assert x in s

    def test_contains_non_int_types(self) -> None:
        s = IntervalSet([(1, 5)])
        assert "2" not in s
        assert None not in s
        assert (1, 5) not in s
        assert 1.5 not in s
        assert 2.0 in s
        assert float("nan") not in s
        assert float("inf") not in s
        assert float("-inf") not in s

    def test_len_total_bool(self) -> None:
        s = IntervalSet()
        assert len(s) == 0
        assert s.total() == 0
        assert not s
        s.add(0, 1)
        assert len(s) == 1
        assert s.total() == 1
        assert bool(s)
        s.add(10, 20)
        assert len(s) == 2
        assert s.total() == 11


# ---------------------------------------------------------------------------
# R5: iteration and equality
# ---------------------------------------------------------------------------


class TestIterationAndEquality:
    def test_iteration_ascending_and_repeatable(self) -> None:
        s = IntervalSet([(20, 25), (1, 3), (10, 12), (3, 5)])
        expected = [(1, 5), (10, 12), (20, 25)]
        assert list(s) == expected
        assert list(s) == expected
        assert all(isinstance(t, tuple) and len(t) == 2 for t in s)

    def test_equality(self) -> None:
        a = IntervalSet([(1, 3), (3, 6), (10, 12)])
        b = IntervalSet([(1, 12)])
        b.remove(6, 10)
        assert a == b
        assert a == a
        assert not (a != b)

        # Different length
        c = IntervalSet([(1, 6), (10, 11), (11, 12)])
        assert a == c  # (10,11)+(11,12) merged!

        # Same length and same total, different intervals
        d = IntervalSet([(1, 6), (11, 13)])
        assert len(a) == len(d)
        assert a.total() == d.total()
        assert a != d

        # Non-IntervalSet comparison
        assert (a == [(1, 6), (10, 12)]) is False
        assert (a == "IntervalSet") is False
        assert IntervalSet() == IntervalSet()

    def test_repr_and_copy_init(self) -> None:
        empty = IntervalSet()
        assert repr(empty) == "IntervalSet()"
        s = IntervalSet([(1, 3), (5, 7)])
        assert repr(s) == "IntervalSet([(1, 3), (5, 7)])"
        copy = IntervalSet(s)
        assert copy == s
        copy.add(3, 5)
        assert list(s) == [(1, 3), (5, 7)]
        assert list(copy) == [(1, 7)]


# ---------------------------------------------------------------------------
# R6: set operations |, &, -
# ---------------------------------------------------------------------------


class TestSetOperations:
    def test_union_intersection_difference(self) -> None:
        a = IntervalSet([(1, 5), (10, 20), (30, 40)])
        b = IntervalSet([(5, 12), (15, 17), (25, 35)])
        a_snap = list(a)
        b_snap = list(b)

        u = a | b
        assert list(u) == [(1, 20), (25, 40)]
        assert_valid_tree(u)

        inter = a & b
        assert list(inter) == [(10, 12), (15, 17), (30, 35)]
        assert_valid_tree(inter)

        diff_ab = a - b
        assert list(diff_ab) == [(1, 5), (12, 15), (17, 20), (35, 40)]
        assert_valid_tree(diff_ab)

        diff_ba = b - a
        assert list(diff_ba) == [(5, 10), (25, 30)]
        assert_valid_tree(diff_ba)

        # Operands untouched
        assert list(a) == a_snap
        assert list(b) == b_snap

        # Returned objects are independent
        u.add(100, 200)
        inter.remove(10, 12)
        diff_ab.add(5, 10)
        assert list(a) == a_snap
        assert list(b) == b_snap

    def test_set_ops_edge_cases(self) -> None:
        empty = IntervalSet()
        a = IntervalSet([(1, 3), (5, 7)])
        touch = IntervalSet([(3, 5)])

        assert (a | empty) == a
        assert (empty | a) == a
        assert (a & empty) == empty
        assert (a - empty) == a
        assert (empty - a) == empty

        # Touching
        assert list(a | touch) == [(1, 7)]
        assert list(a & touch) == []
        assert (a - touch) == a

        # Self operations return new objects
        u_self = a | a
        i_self = a & a
        d_self = a - a
        assert u_self == a and u_self is not a
        assert i_self == a and i_self is not a
        assert d_self == empty

        # Unsupported types
        with pytest.raises(TypeError):
            _ = a | [(1, 2)]  # type: ignore[operator]
        with pytest.raises(TypeError):
            _ = a & [(1, 2)]  # type: ignore[operator]
        with pytest.raises(TypeError):
            _ = a - [(1, 2)]  # type: ignore[operator]


# ---------------------------------------------------------------------------
# R7: gaps(lo, hi)
# ---------------------------------------------------------------------------


class TestGaps:
    def test_gaps_basic_cases(self) -> None:
        empty = IntervalSet()
        assert empty.gaps(0, 10) == [(0, 10)]
        assert empty.gaps(5, 5) == []
        assert empty.gaps(10, 5) == []

        s = IntervalSet([(2, 5), (7, 9), (12, 20)])
        assert s.gaps(0, 10) == [(0, 2), (5, 7), (9, 10)]
        assert s.gaps(2, 9) == [(5, 7)]
        assert s.gaps(3, 8) == [(5, 7)]
        assert s.gaps(5, 7) == [(5, 7)]
        assert s.gaps(12, 20) == []
        assert s.gaps(14, 18) == []
        assert s.gaps(-5, 2) == [(-5, 2)]
        assert s.gaps(20, 25) == [(20, 25)]
        assert s.gaps(25, 30) == [(25, 30)]

    def test_gaps_across_many_leaves(self) -> None:
        s = IntervalSet((2 * i, 2 * i + 1) for i in range(500))
        assert_valid_tree(s)
        assert s.gaps(100, 110) == [(101, 102), (103, 104), (105, 106), (107, 108), (109, 110)]
        assert s.gaps(-2, 4) == [(-2, 0), (1, 2), (3, 4)]


# ---------------------------------------------------------------------------
# Randomized differential tests + small-fanout deep-tree stress test
# ---------------------------------------------------------------------------


class TestRandomizedAndTreeInvariants:
    def test_small_fanout_deep_tree_differential(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Force deep B+ trees (MIN=2, MAX=4) to exercise every split/join/rebalance branch."""
        monkeypatch.setattr(mod, "_MIN_LEAF", 2)
        monkeypatch.setattr(mod, "_MAX_LEAF", 4)
        monkeypatch.setattr(mod, "_MIN_INTERNAL", 2)
        monkeypatch.setattr(mod, "_MAX_INTERNAL", 4)

        rng = random.Random(42)
        s = IntervalSet()
        ref: set[int] = set()

        for step in range(1500):
            op = rng.random()
            if op < 0.45:
                a = rng.randint(-60, 60)
                b = a + rng.randint(-3, 15)
                s.add(a, b)
                if b > a:
                    ref.update(range(a, b))
            elif op < 0.85:
                a = rng.randint(-60, 60)
                b = a + rng.randint(-3, 25)
                s.remove(a, b)
                if b > a:
                    ref.difference_update(range(a, b))
            else:
                # Wide sweep add or remove to exercise multi-subtree split/join
                a = rng.randint(-70, 0)
                b = rng.randint(0, 70)
                if rng.random() < 0.5:
                    s.add(a, b)
                    if b > a:
                        ref.update(range(a, b))
                else:
                    s.remove(a, b)
                    if b > a:
                        ref.difference_update(range(a, b))

            assert_valid_tree(s)
            assert list(s) == ref_intervals(ref)
            assert s.total() == len(ref)

            if step % 25 == 0:
                for x in range(-65, 66, 7):
                    assert (x in s) == (x in ref)
                lo = rng.randint(-70, 70)
                hi = rng.randint(-70, 70)
                assert s.gaps(lo, hi) == ref_gaps(ref, lo, hi)

    def test_small_fanout_set_ops_differential(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(mod, "_MIN_LEAF", 2)
        monkeypatch.setattr(mod, "_MAX_LEAF", 4)
        monkeypatch.setattr(mod, "_MIN_INTERNAL", 2)
        monkeypatch.setattr(mod, "_MAX_INTERNAL", 4)

        rng = random.Random(12345)
        for _ in range(100):
            s1, r1 = IntervalSet(), set()
            s2, r2 = IntervalSet(), set()
            for _ in range(40):
                a = rng.randint(-50, 50)
                b = a + rng.randint(0, 8)
                s1.add(a, b)
                r1.update(range(a, b))
                c = rng.randint(-50, 50)
                d = c + rng.randint(0, 8)
                s2.add(c, d)
                r2.update(range(c, d))

            u = s1 | s2
            i = s1 & s2
            d = s1 - s2
            assert_valid_tree(u)
            assert_valid_tree(i)
            assert_valid_tree(d)
            assert list(u) == ref_intervals(r1 | r2)
            assert list(i) == ref_intervals(r1 & r2)
            assert list(d) == ref_intervals(r1 - r2)
            assert (i | d) == s1
            assert (i & d) == IntervalSet()

    def test_medium_fanout_underfull_internal_joins(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Use MIN=4, MAX=8 so internal roots can have 2..3 children (< MIN_INTERNAL),
        exercising all underfull-internal merge & redistribute branches in _join/_join_left/_join_right.
        """
        monkeypatch.setattr(mod, "_MIN_LEAF", 4)
        monkeypatch.setattr(mod, "_MAX_LEAF", 8)
        monkeypatch.setattr(mod, "_MIN_INTERNAL", 4)
        monkeypatch.setattr(mod, "_MAX_INTERNAL", 8)

        # Build a height-3+ tree with 400 disjoint intervals
        base_intervals = [(2 * i, 2 * i + 1) for i in range(400)]

        # Test asymmetric deletes leaving tiny left + big right, big left + tiny right, etc.
        for lo, hi in [
            (20, 760),   # small left + small right
            (10, 400),   # tiny left + large right (exercises _join_left at multiple heights)
            (400, 790),  # large left + tiny right (exercises _join_right at multiple heights)
            (50, 500),   # medium left + large right (internal root with < 4 children)
            (300, 750),  # large left + medium right (internal root with < 4 children)
            (100, 700),  # medium left + medium right (same height internal merge/split)
        ]:
            s = IntervalSet(base_intervals)
            ref = {2 * i for i in range(400)}
            assert s._root.height >= 3
            assert_valid_tree(s)

            s.remove(lo, hi)
            ref.difference_update(range(lo, hi))
            assert_valid_tree(s)
            assert list(s) == ref_intervals(ref)
            assert s.total() == len(ref)

        # Also run randomized multi-height operations with fanout 4..8
        rng = random.Random(777)
        s = IntervalSet(base_intervals)
        ref = {2 * i for i in range(400)}
        for step in range(400):
            a = rng.randint(-10, 810)
            b = a + rng.randint(-5, 300)
            if rng.random() < 0.5:
                s.add(a, b)
                if b > a:
                    ref.update(range(a, b))
            else:
                s.remove(a, b)
                if b > a:
                    ref.difference_update(range(a, b))
            assert_valid_tree(s)
            if step % 20 == 0:
                assert list(s) == ref_intervals(ref)
                assert s.total() == len(ref)
        assert list(s) == ref_intervals(ref)

    def test_default_fanout_multi_level_tree(self) -> None:
        """Build a 3-level tree with default fanout (32..64) and exercise range ops."""
        # 5000 disjoint intervals -> ~100 leaves -> height 2 internal tree
        s = IntervalSet()
        for i in range(5000, 0, -1):  # descending order (worst case for naive lists)
            s.add(2 * i, 2 * i + 1)
        assert_valid_tree(s)
        assert len(s) == 5000
        assert s.total() == 5000
        assert s._root.height >= 2

        # Delete middle 4000 intervals in one call
        s.remove(1000, 9000)
        assert_valid_tree(s)
        assert len(s) == 1000
        assert s.total() == 1000

        # Merge remaining into one giant interval
        s.add(0, 20000)
        assert_valid_tree(s)
        assert list(s) == [(0, 20000)]


# ---------------------------------------------------------------------------
# R8: performance / complexity verification
# ---------------------------------------------------------------------------


class TestPerformance:
    def test_large_scale_operations_are_fast(self) -> None:
        n = 50_000
        t0 = time.perf_counter()

        # Descending inserts (would be O(n^2) on a plain list)
        s = IntervalSet()
        for i in range(n - 1, -1, -1):
            s.add(2 * i, 2 * i + 1)
        assert len(s) == n
        assert s.total() == n

        # 50k membership queries
        hits = sum(1 for i in range(0, 2 * n, 2) if i in s)
        misses = sum(1 for i in range(1, 2 * n, 2) if i in s)
        assert hits == n
        assert misses == 0

        # Random adds & removes
        rng = random.Random(99)
        for _ in range(10_000):
            x = rng.randint(0, 2 * n)
            s.remove(x, x + 5)
            s.add(x, x + 2)

        # Gaps on a small window inside large set
        g = s.gaps(n, n + 100)
        assert isinstance(g, list)

        # Bulk set operations
        t = IntervalSet((2 * i + 1, 2 * i + 2) for i in range(n))
        u = s | t
        inter = s & t
        diff = s - t
        assert u.total() == s.total() + t.total() - inter.total()
        assert diff.total() == s.total() - inter.total()

        elapsed = time.perf_counter() - t0
        assert elapsed < 10.0, f"Operations too slow ({elapsed:.2f}s); expected O(log n + k)"
