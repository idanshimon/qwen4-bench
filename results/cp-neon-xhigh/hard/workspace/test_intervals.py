"""Comprehensive pytest suite for intervals.IntervalSet (R1-R8)."""

from __future__ import annotations

import ast
import random
import time
from pathlib import Path

import pytest

from intervals import IntervalSet, _Internal, _Leaf


# ---------------------------------------------------------------------------
# Structural invariant checker for the B+ tree backing IntervalSet
# ---------------------------------------------------------------------------


def assert_tree_invariants(s: IntervalSet) -> None:
    """Exhaustively validate every B+ tree and canonical interval invariant."""
    min_deg = type(s)._MIN_DEG
    max_deg = type(s)._MAX_DEG
    root = s._root

    all_intervals: list[tuple[int, int]] = []

    def check(node: _Leaf | _Internal, is_root: bool) -> tuple[int, int, int]:
        """Return (height, count, total) after validating node and its subtree."""
        if isinstance(node, _Leaf):
            assert node.height == 0
            assert len(node.starts) == len(node.ends)
            n = len(node.starts)
            if is_root:
                assert 0 <= n <= max_deg
            else:
                assert min_deg <= n <= max_deg
            calc_total = 0
            for st, en in zip(node.starts, node.ends):
                assert st < en, f"Non-positive interval ({st}, {en})"
                calc_total += en - st
                all_intervals.append((st, en))
            assert node.total == calc_total
            assert node.count == n
            if n > 0:
                assert node.max_start == node.starts[-1]
                assert node.max_end == node.ends[-1]
            return 0, n, calc_total

        assert isinstance(node, _Internal)
        k = len(node.children)
        assert len(node.max_starts) == k
        assert len(node.max_ends) == k
        if is_root:
            assert 2 <= k <= max_deg
        else:
            assert min_deg <= k <= max_deg

        total_count = 0
        total_span = 0
        expected_child_height = node.height - 1
        assert expected_child_height >= 0

        for i, child in enumerate(node.children):
            ch_h, ch_cnt, ch_tot = check(child, is_root=False)
            assert ch_h == expected_child_height
            assert ch_cnt > 0
            assert node.max_starts[i] == child.max_start
            assert node.max_ends[i] == child.max_end
            total_count += ch_cnt
            total_span += ch_tot

        assert node.count == total_count
        assert node.total == total_span
        assert node.max_start == node.max_starts[-1]
        assert node.max_end == node.max_ends[-1]
        return node.height, total_count, total_span

    _, cnt, tot = check(root, is_root=True)
    assert len(s) == cnt
    assert s.total() == tot
    assert list(s) == all_intervals

    # Strict canonical ordering: disjoint AND non-touching (prev_end < next_start)
    for i in range(len(all_intervals) - 1):
        assert all_intervals[i][1] < all_intervals[i + 1][0], (
            f"Intervals not strictly disjoint/non-touching: "
            f"{all_intervals[i]} vs {all_intervals[i + 1]}"
        )


class TinyTreeIntervalSet(IntervalSet):
    """Subclass with tiny branching factor to force deep trees and constant rebalancing."""

    _MIN_DEG = 2
    _MAX_DEG = 4


# ---------------------------------------------------------------------------
# R1: add(start, end) and merging overlapping/touching intervals
# ---------------------------------------------------------------------------


class TestAdd:
    def test_add_single_and_disjoint(self) -> None:
        s = IntervalSet()
        s.add(10, 20)
        s.add(1, 5)
        s.add(30, 31)
        assert list(s) == [(1, 5), (10, 20), (30, 31)]
        assert len(s) == 3
        assert s.total() == 15
        assert_tree_invariants(s)

    def test_add_touching_merges(self) -> None:
        s = IntervalSet()
        s.add(1, 3)
        s.add(3, 5)
        assert list(s) == [(1, 5)]
        assert len(s) == 1
        assert s.total() == 4

        # Touching on the left
        s.add(-2, 1)
        assert list(s) == [(-2, 5)]
        assert s.total() == 7
        assert_tree_invariants(s)

    def test_add_non_touching_gap_of_one_stays_separate(self) -> None:
        s = IntervalSet()
        s.add(1, 3)
        s.add(4, 6)
        assert list(s) == [(1, 3), (4, 6)]
        assert 3 not in s
        assert s.total() == 4
        assert_tree_invariants(s)

    def test_add_bridging_two_and_many_intervals(self) -> None:
        s = IntervalSet([(1, 3), (5, 7), (9, 11), (13, 15)])
        s.add(3, 5)
        assert list(s) == [(1, 7), (9, 11), (13, 15)]

        # Bridge everything via partial overlaps
        s.add(6, 14)
        assert list(s) == [(1, 15)]
        assert len(s) == 1
        assert s.total() == 14
        assert_tree_invariants(s)

    def test_add_contained_and_duplicate_noop(self) -> None:
        s = IntervalSet([(1, 10)])
        s.add(1, 10)
        s.add(2, 8)
        s.add(1, 5)
        s.add(5, 10)
        assert list(s) == [(1, 10)]
        assert s.total() == 9
        assert_tree_invariants(s)

    def test_add_superset_replaces_all(self) -> None:
        s = IntervalSet([(1, 2), (4, 5), (7, 8)])
        s.add(0, 10)
        assert list(s) == [(0, 10)]
        assert len(s) == 1
        assert s.total() == 10
        assert_tree_invariants(s)

    def test_add_negative_and_large_integers(self) -> None:
        big = 10**40
        s = IntervalSet()
        s.add(-big, -big + 10)
        s.add(-5, 5)
        s.add(big - 10, big)
        assert list(s) == [(-big, -big + 10), (-5, 5), (big - 10, big)]
        assert s.total() == 30
        assert -big in s
        assert (-big + 10) not in s
        assert (big - 1) in s
        assert big not in s
        assert_tree_invariants(s)


# ---------------------------------------------------------------------------
# R2: remove(start, end) and splitting
# ---------------------------------------------------------------------------


class TestRemove:
    def test_remove_splits_single_interval(self) -> None:
        s = IntervalSet([(1, 10)])
        s.remove(3, 7)
        assert list(s) == [(1, 3), (7, 10)]
        assert len(s) == 2
        assert s.total() == 5
        assert_tree_invariants(s)

    def test_remove_single_element_from_middle(self) -> None:
        s = IntervalSet([(0, 5)])
        s.remove(2, 3)
        assert list(s) == [(0, 2), (3, 5)]
        assert 2 not in s
        assert 1 in s and 3 in s
        assert s.total() == 4
        assert_tree_invariants(s)

    def test_remove_trims_left_and_right(self) -> None:
        s = IntervalSet([(1, 10)])
        s.remove(1, 4)
        assert list(s) == [(4, 10)]
        s.remove(7, 10)
        assert list(s) == [(4, 7)]
        s.remove(0, 5)
        assert list(s) == [(5, 7)]
        s.remove(6, 20)
        assert list(s) == [(5, 6)]
        s.remove(5, 6)
        assert list(s) == []
        assert len(s) == 0
        assert s.total() == 0
        assert_tree_invariants(s)

    def test_remove_touching_boundaries_is_noop(self) -> None:
        s = IntervalSet([(3, 7)])
        s.remove(0, 3)
        s.remove(7, 10)
        assert list(s) == [(3, 7)]
        assert s.total() == 4
        assert_tree_invariants(s)

    def test_remove_spanning_multiple_intervals(self) -> None:
        s = IntervalSet([(1, 4), (6, 9), (11, 14), (16, 20)])
        s.remove(3, 18)
        assert list(s) == [(1, 3), (18, 20)]
        assert s.total() == 4
        assert_tree_invariants(s)

    def test_remove_from_empty_and_disjoint_gaps(self) -> None:
        s = IntervalSet()
        s.remove(-10, 10)
        assert list(s) == []

        s.add(1, 3)
        s.add(10, 15)
        s.remove(4, 9)
        s.remove(-5, 0)
        s.remove(20, 30)
        assert list(s) == [(1, 3), (10, 15)]
        assert_tree_invariants(s)


# ---------------------------------------------------------------------------
# R3: Empty and inverted ranges
# ---------------------------------------------------------------------------


class TestEmptyAndInvertedRanges:
    @pytest.mark.parametrize("start,end", [(0, 0), (5, 5), (-3, -3), (5, 4), (10, -10)])
    def test_add_remove_empty_or_inverted_noop(self, start: int, end: int) -> None:
        s = IntervalSet()
        s.add(start, end)
        assert len(s) == 0
        assert s.total() == 0

        s.add(0, 10)
        s.add(start, end)
        assert list(s) == [(0, 10)]
        s.remove(start, end)
        assert list(s) == [(0, 10)]
        assert_tree_invariants(s)

    def test_constructor_ignores_empty_and_inverted(self) -> None:
        s = IntervalSet([(5, 5), (10, 2), (1, 3), (3, 4), (-1, -5)])
        assert list(s) == [(1, 4)]
        assert_tree_invariants(s)


# ---------------------------------------------------------------------------
# R4: Membership, len, total, bool
# ---------------------------------------------------------------------------


class TestMembershipLenTotal:
    def test_membership_half_open_semantics(self) -> None:
        s = IntervalSet([(-5, -2), (0, 1), (4, 8)])
        expected = {-5, -4, -3, 0, 4, 5, 6, 7}
        for x in range(-10, 12):
            assert (x in s) == (x in expected)
        assert len(s) == 3
        assert bool(s) is True
        assert s.total() == len(expected)

    def test_empty_set_len_total_bool(self) -> None:
        s = IntervalSet()
        assert len(s) == 0
        assert s.total() == 0
        assert bool(s) is False
        assert 0 not in s

    def test_non_integer_membership(self) -> None:
        s = IntervalSet([(1, 5)])
        assert 2.5 not in s
        assert 1.1 not in s
        assert 2.0 in s
        assert 5.0 not in s
        assert float("inf") not in s
        assert float("-inf") not in s
        assert float("nan") not in s
        assert "2" not in s
        assert None not in s
        assert (1, 5) not in s


# ---------------------------------------------------------------------------
# R5: Iteration and Equality
# ---------------------------------------------------------------------------


class TestIterationAndEquality:
    def test_iteration_ascending_and_independent(self) -> None:
        s = IntervalSet([(10, 12), (1, 3), (5, 7)])
        it1 = iter(s)
        it2 = iter(s)
        assert next(it1) == (1, 3)
        assert list(it2) == [(1, 3), (5, 7), (10, 12)]
        assert list(it1) == [(5, 7), (10, 12)]

    def test_equality_and_inequality(self) -> None:
        a = IntervalSet()
        a.add(1, 3)
        a.add(3, 6)
        a.add(10, 20)
        a.remove(12, 15)

        b = IntervalSet([(1, 6), (10, 12), (15, 20)])
        assert a == b
        assert not (a != b)
        assert a == a

        # Same len and same total, different intervals
        c = IntervalSet([(1, 6), (10, 12), (16, 21)])
        assert len(a) == len(c) and a.total() == c.total()
        assert a != c
        assert not (a == c)

        # Different types
        assert (a == [(1, 6), (10, 12), (15, 20)]) is False
        assert (a != [(1, 6), (10, 12), (15, 20)]) is True
        assert (a == None) is False  # noqa: E711

    def test_unhashable_and_repr(self) -> None:
        s = IntervalSet([(1, 3), (5, 7)])
        with pytest.raises(TypeError):
            hash(s)
        assert repr(s) == "IntervalSet([(1, 3), (5, 7)])"
        assert repr(IntervalSet()) == "IntervalSet([])"


# ---------------------------------------------------------------------------
# R6: Set operations |, &, -
# ---------------------------------------------------------------------------


class TestSetOperations:
    def test_union_intersection_difference_basic(self) -> None:
        s = IntervalSet([(1, 5), (10, 15)])
        t = IntervalSet([(3, 7), (15, 20)])
        s_before = list(s)
        t_before = list(t)

        u = s | t
        i = s & t
        d1 = s - t
        d2 = t - s

        assert list(u) == [(1, 7), (10, 20)]
        assert list(i) == [(3, 5)]
        assert list(d1) == [(1, 3), (10, 15)]
        assert list(d2) == [(5, 7), (15, 20)]

        # Operands untouched
        assert list(s) == s_before
        assert list(t) == t_before

        # Returned objects are distinct and mutating them doesn't affect s or t
        u.add(100, 200)
        i.add(100, 200)
        d1.add(100, 200)
        assert list(s) == s_before
        assert list(t) == t_before
        assert_tree_invariants(u)
        assert_tree_invariants(i)
        assert_tree_invariants(d1)
        assert_tree_invariants(d2)

    def test_set_operations_edge_cases_and_aliasing(self) -> None:
        s = IntervalSet([(1, 4), (8, 12)])
        empty = IntervalSet()

        # Empty operand returns NEW IntervalSet (not aliased to s)
        u1 = s | empty
        u2 = empty | s
        d1 = s - empty
        assert u1 == s and u1 is not s
        assert u2 == s and u2 is not s
        assert d1 == s and d1 is not s
        u1.add(50, 60)
        u2.add(50, 60)
        d1.add(50, 60)
        assert list(s) == [(1, 4), (8, 12)]

        assert (empty - s) == empty
        assert (s & empty) == empty
        assert (empty & s) == empty

        # Self-aliasing
        su = s | s
        si = s & s
        sd = s - s
        assert su == s and su is not s
        assert si == s and si is not s
        assert sd == empty and sd is not s
        su.remove(1, 4)
        si.remove(1, 4)
        assert list(s) == [(1, 4), (8, 12)]

    def test_set_operations_disjoint_and_touching(self) -> None:
        a = IntervalSet([(1, 3), (5, 7)])
        b = IntervalSet([(3, 5), (7, 9)])
        assert list(a | b) == [(1, 9)]
        assert list(a & b) == []
        assert list(a - b) == [(1, 3), (5, 7)]
        assert list(b - a) == [(3, 5), (7, 9)]

        far = IntervalSet([(100, 200)])
        assert list(a & far) == []
        assert list(a - far) == [(1, 3), (5, 7)]
        assert list(a | far) == [(1, 3), (5, 7), (100, 200)]

    def test_set_operations_invalid_type_raises(self) -> None:
        s = IntervalSet([(1, 3)])
        with pytest.raises(TypeError):
            _ = s | {1, 2}  # type: ignore[operator]
        with pytest.raises(TypeError):
            _ = s & [(1, 3)]  # type: ignore[operator]
        with pytest.raises(TypeError):
            _ = s - (1, 3)  # type: ignore[operator]

    def test_copy_independence(self) -> None:
        s = IntervalSet((i * 2, i * 2 + 1) for i in range(300))
        c = s.copy()
        assert c == s and c is not s
        c.add(0, 600)
        assert len(c) == 1
        assert len(s) == 300
        assert_tree_invariants(s)
        assert_tree_invariants(c)


# ---------------------------------------------------------------------------
# R7: gaps(lo, hi)
# ---------------------------------------------------------------------------


class TestGaps:
    def test_gaps_basic_cases(self) -> None:
        s = IntervalSet([(1, 3), (5, 7), (9, 12)])
        assert s.gaps(0, 10) == [(0, 1), (3, 5), (7, 9)]
        assert s.gaps(2, 10) == [(3, 5), (7, 9)]
        assert s.gaps(1, 9) == [(3, 5), (7, 9)]
        assert s.gaps(1, 3) == []
        assert s.gaps(1, 2) == []
        assert s.gaps(3, 5) == [(3, 5)]
        assert s.gaps(-5, 0) == [(-5, 0)]
        assert s.gaps(12, 20) == [(12, 20)]
        assert s.gaps(10, 15) == [(12, 15)]
        assert s.gaps(0, 15) == [(0, 1), (3, 5), (7, 9), (12, 15)]

    def test_gaps_empty_set_and_empty_or_inverted_range(self) -> None:
        empty = IntervalSet()
        assert empty.gaps(0, 10) == [(0, 10)]
        assert empty.gaps(5, 5) == []
        assert empty.gaps(10, 0) == []

        s = IntervalSet([(0, 10)])
        assert s.gaps(5, 5) == []
        assert s.gaps(8, 2) == []
        assert s.gaps(0, 10) == []
        assert s.gaps(2, 8) == []

    def test_gaps_touching_boundaries(self) -> None:
        s = IntervalSet([(0, 3), (10, 15)])
        assert s.gaps(3, 10) == [(3, 10)]
        assert s.gaps(2, 11) == [(3, 10)]

    def test_gaps_on_deep_tree(self) -> None:
        s = TinyTreeIntervalSet((i * 10, i * 10 + 4) for i in range(200))
        assert_tree_invariants(s)
        assert s.gaps(500, 525) == [(504, 510), (514, 520), (524, 525)]
        assert s.gaps(501, 503) == []
        assert s.gaps(504, 510) == [(504, 510)]
        assert s.gaps(-10, 5) == [(-10, 0), (4, 5)]
        assert s.gaps(2000, 2050) == [(2000, 2050)]


# ---------------------------------------------------------------------------
# Differential / Fuzz testing against Python set[int] oracle
# ---------------------------------------------------------------------------


def _set_to_intervals(ref: set[int]) -> list[tuple[int, int]]:
    if not ref:
        return []
    pts = sorted(ref)
    out: list[tuple[int, int]] = []
    start = prev = pts[0]
    for x in pts[1:]:
        if x == prev + 1:
            prev = x
        else:
            out.append((start, prev + 1))
            start = prev = x
    out.append((start, prev + 1))
    return out


class TestDifferentialAndTreeInvariants:
    @pytest.mark.parametrize("cls", [IntervalSet, TinyTreeIntervalSet])
    def test_randomized_add_remove_membership_gaps(self, cls: type[IntervalSet]) -> None:
        rng = random.Random(20261210)
        lo_bound, hi_bound = -120, 120
        s = cls()
        ref: set[int] = set()

        for step in range(800):
            op = rng.choices(["add", "remove", "add_wide", "remove_wide"], weights=[45, 45, 5, 5])[
                0
            ]
            if op == "add":
                a = rng.randint(lo_bound, hi_bound)
                b = a + rng.randint(-3, 15)
                s.add(a, b)
                if a < b:
                    ref.update(range(a, b))
            elif op == "remove":
                a = rng.randint(lo_bound, hi_bound)
                b = a + rng.randint(-3, 15)
                s.remove(a, b)
                if a < b:
                    ref.difference_update(range(a, b))
            elif op == "add_wide":
                a = rng.randint(lo_bound, hi_bound)
                b = rng.randint(lo_bound, hi_bound)
                s.add(a, b)
                if a < b:
                    ref.update(range(a, b))
            else:
                a = rng.randint(lo_bound, hi_bound)
                b = rng.randint(lo_bound, hi_bound)
                s.remove(a, b)
                if a < b:
                    ref.difference_update(range(a, b))

            assert_tree_invariants(s)
            expected_intervals = _set_to_intervals(ref)
            assert list(s) == expected_intervals
            assert len(s) == len(expected_intervals)
            assert s.total() == len(ref)

            # Spot-check membership & gaps every few steps
            if step % 20 == 0:
                for x in range(lo_bound - 2, hi_bound + 2, 3):
                    assert (x in s) == (x in ref)
                g_lo = rng.randint(lo_bound - 10, hi_bound + 10)
                g_hi = rng.randint(lo_bound - 10, hi_bound + 10)
                expected_gaps = (
                    _set_to_intervals(set(range(g_lo, g_hi)) - ref) if g_lo < g_hi else []
                )
                assert s.gaps(g_lo, g_hi) == expected_gaps
                # Also verify gaps identity: s.gaps(lo, hi) == list(IntervalSet([(lo, hi)]) - s)
                assert s.gaps(g_lo, g_hi) == list(cls([(g_lo, g_hi)]) - s)

    @pytest.mark.parametrize("cls", [IntervalSet, TinyTreeIntervalSet])
    def test_randomized_set_operations_against_oracle(self, cls: type[IntervalSet]) -> None:
        rng = random.Random(42)
        for _ in range(100):
            s = cls()
            t = cls()
            ref_s: set[int] = set()
            ref_t: set[int] = set()
            for _ in range(30):
                a = rng.randint(-60, 60)
                b = a + rng.randint(0, 10)
                s.add(a, b)
                ref_s.update(range(a, b))
                c = rng.randint(-60, 60)
                d = c + rng.randint(0, 10)
                t.add(c, d)
                ref_t.update(range(c, d))

            s_snap = list(s)
            t_snap = list(t)

            u = s | t
            inter = s & t
            diff_st = s - t
            diff_ts = t - s

            assert list(s) == s_snap
            assert list(t) == t_snap
            assert list(u) == _set_to_intervals(ref_s | ref_t)
            assert list(inter) == _set_to_intervals(ref_s & ref_t)
            assert list(diff_st) == _set_to_intervals(ref_s - ref_t)
            assert list(diff_ts) == _set_to_intervals(ref_t - ref_s)

            for res in (u, inter, diff_st, diff_ts):
                assert_tree_invariants(res)

            # Algebraic identities
            assert (s | t) == (t | s)
            assert (s & t) == (t & s)
            assert ((s - t) | (s & t)) == s
            assert ((s - t) & t) == cls()

    def test_deep_tiny_tree_height_growth_and_collapse(self) -> None:
        """Force height >= 4 on TinyTreeIntervalSet via ascending, descending, random, and bulk collapse."""
        s = TinyTreeIntervalSet()
        # Descending inserts (worst case for naive lists; stresses left spine splits)
        for i in range(400, 0, -1):
            s.add(i * 3, i * 3 + 1)
        assert s._root.height >= 3
        assert len(s) == 400
        assert s.total() == 400
        assert_tree_invariants(s)

        # Merge middle 301 intervals (i=50..350 inclusive) in one call (triggers multi-leaf split/join)
        s.add(50 * 3, 350 * 3 + 1)
        assert_tree_invariants(s)
        assert len(s) == 100

        # Split the huge merged interval many times via remove
        for x in range(50 * 3 + 1, 350 * 3, 2):
            s.remove(x, x + 1)
        assert_tree_invariants(s)

        # Wipe entire tree in one remove -> collapses to empty height-0 leaf
        s.remove(-1000, 10000)
        assert len(s) == 0
        assert s.total() == 0
        assert s._root.height == 0
        assert_tree_invariants(s)

    def test_deep_tree_bulk_build_all_sizes(self) -> None:
        """Verify bottom-up _build_canonical across boundary sizes for TinyTreeIntervalSet."""
        for n in range(0, 80):
            s = TinyTreeIntervalSet((i * 2, i * 2 + 1) for i in range(n))
            assert_tree_invariants(s)
            assert len(s) == n
            assert s.total() == n


# ---------------------------------------------------------------------------
# R8: Complexity, bisect usage, and large-scale performance
# ---------------------------------------------------------------------------


class TestPerformanceAndR8:
    def test_uses_bisect_and_stdlib_only(self) -> None:
        src = Path(__file__).with_name("intervals.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        imported_modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_modules.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module.split(".")[0])
        assert "bisect" in imported_modules
        # Verify stdlib only
        import sys

        for mod in imported_modules:
            assert mod in sys.stdlib_module_names, f"Non-stdlib import: {mod}"

    def test_large_scale_random_descending_ascending_and_contains(self) -> None:
        n = 50_000
        rng = random.Random(12345)

        # 1. Descending inserts (would be O(n^2) on a plain list)
        t0 = time.perf_counter()
        s_desc = IntervalSet()
        for i in range(n - 1, -1, -1):
            s_desc.add(i * 2, i * 2 + 1)
        t_desc = time.perf_counter() - t0
        assert len(s_desc) == n
        assert s_desc.total() == n
        assert t_desc < 3.0, f"Descending {n} adds too slow: {t_desc:.3f}s"
        assert_tree_invariants(s_desc)

        # 2. Random-order inserts (would be O(n^2) on a plain list)
        order = list(range(n))
        rng.shuffle(order)
        t0 = time.perf_counter()
        s_rand = IntervalSet()
        for i in order:
            s_rand.add(i * 2, i * 2 + 1)
        t_rand = time.perf_counter() - t0
        assert s_rand == s_desc
        assert t_rand < 3.0, f"Random {n} adds too slow: {t_rand:.3f}s"
        assert_tree_invariants(s_rand)

        # 3. 100,000 contains queries (O(log n))
        queries = [rng.randint(-10, 2 * n + 10) for _ in range(100_000)]
        t0 = time.perf_counter()
        hits = sum(1 for q in queries if q in s_rand)
        t_contains = time.perf_counter() - t0
        assert hits > 0
        assert t_contains < 2.0, f"100k contains too slow: {t_contains:.3f}s"

        # 4. Localized gaps query inside 50k intervals (O(log n + k))
        t0 = time.perf_counter()
        for _ in range(1_000):
            g = s_rand.gaps(50_000, 50_020)
            assert len(g) == 10
        t_gaps = time.perf_counter() - t0
        assert t_gaps < 1.0, f"1k localized gaps queries too slow: {t_gaps:.3f}s"

        # 5. Random removes of half the intervals (would be O(n^2) on a plain list)
        rng.shuffle(order)
        t0 = time.perf_counter()
        for i in order[: n // 2]:
            s_rand.remove(i * 2, i * 2 + 1)
        t_rem = time.perf_counter() - t0
        assert len(s_rand) == n - n // 2
        assert t_rem < 3.0, f"Random {n // 2} removes too slow: {t_rem:.3f}s"
        assert_tree_invariants(s_rand)

        # 6. Single huge merge touching all remaining k = 25,000 intervals
        t0 = time.perf_counter()
        s_rand.add(0, 2 * n)
        t_merge = time.perf_counter() - t0
        assert list(s_rand) == [(0, 2 * n)]
        assert t_merge < 0.1, f"Bulk merge too slow: {t_merge:.3f}s"
        assert_tree_invariants(s_rand)

    def test_scaling_is_subquadratic_for_random_inserts(self) -> None:
        """Verify 10x input growth takes far less than 100x time (rules out O(n^2))."""

        def bench(count: int) -> float:
            rng = random.Random(999)
            keys = list(range(count))
            rng.shuffle(keys)
            t0 = time.perf_counter()
            s = IntervalSet()
            for k in keys:
                s.add(k * 2, k * 2 + 1)
            for k in keys[: count // 2]:
                s.remove(k * 2, k * 2 + 1)
            return time.perf_counter() - t0

        t_small = bench(2_000)
        t_large = bench(20_000)
        ratio = t_large / max(t_small, 1e-6)
        # O(n log n) gives ~12-16x; O(n^2) would give ~100x.
        assert ratio < 30.0, f"Scaling ratio {ratio:.1f}x suggests worse than O(n log n)"

    def test_large_scale_set_ops_and_multi_leaf_mutations(self) -> None:
        n = 20_000
        a = IntervalSet((i * 4, i * 4 + 2) for i in range(n))
        b = IntervalSet((i * 4 + 1, i * 4 + 3) for i in range(n))

        t0 = time.perf_counter()
        u = a | b
        inter = a & b
        diff = a - b
        elapsed = time.perf_counter() - t0

        assert len(u) == n and u.total() == 3 * n
        assert len(inter) == n and inter.total() == n
        assert len(diff) == n and diff.total() == n
        assert elapsed < 1.0, f"Large set ops too slow: {elapsed:.3f}s"
        assert_tree_invariants(u)
        assert_tree_invariants(inter)
        assert_tree_invariants(diff)

        # Repeatedly remove/add across leaf boundaries to stress _split/_join
        t0 = time.perf_counter()
        for i in range(0, n, 100):
            u.remove(i * 4, (i + 50) * 4)
            u.add(i * 4, (i + 50) * 4)
        elapsed_sj = time.perf_counter() - t0
        assert elapsed_sj < 1.0, f"Multi-leaf split/join too slow: {elapsed_sj:.3f}s"
        assert_tree_invariants(u)
