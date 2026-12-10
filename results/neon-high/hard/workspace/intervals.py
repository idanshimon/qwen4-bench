"""Sorted, disjoint, half-open integer interval set."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator


class IntervalSet:
    """A set of integers stored as sorted, disjoint, half-open intervals [start, end).

    Invariant:
        - len(_starts) == len(_ends)
        - For every i: _starts[i] < _ends[i]
        - For every i < len - 1: _ends[i] < _starts[i + 1]  (disjoint and non-touching)
        - _total == sum(e - s for s, e in zip(_starts, _ends))
    """

    __slots__ = ("_starts", "_ends", "_total")

    def __init__(self, intervals: Iterable[tuple[int, int]] = ()) -> None:
        if isinstance(intervals, IntervalSet):
            self._starts = intervals._starts.copy()
            self._ends = intervals._ends.copy()
            self._total = intervals._total
            return

        valid = [(s, e) for s, e in intervals if s < e]
        if not valid:
            self._starts: list[int] = []
            self._ends: list[int] = []
            self._total: int = 0
            return

        valid.sort()
        starts: list[int] = []
        ends: list[int] = []
        cur_s, cur_e = valid[0]
        total = 0
        for s, e in valid[1:]:
            if s <= cur_e:
                if e > cur_e:
                    cur_e = e
            else:
                starts.append(cur_s)
                ends.append(cur_e)
                total += cur_e - cur_s
                cur_s, cur_e = s, e
        starts.append(cur_s)
        ends.append(cur_e)
        total += cur_e - cur_s

        self._starts = starts
        self._ends = ends
        self._total = total

    @classmethod
    def _from_raw(
        cls, starts: list[int], ends: list[int], total: int
    ) -> IntervalSet:
        obj = cls.__new__(cls)
        obj._starts = starts
        obj._ends = ends
        obj._total = total
        return obj

    def add(self, start: int, end: int) -> None:
        """Add half-open interval [start, end), merging overlapping or touching intervals."""
        if end <= start:
            return

        starts = self._starts
        ends = self._ends

        # First interval that could overlap or touch [start, end): ends[i] >= start
        lo = bisect_left(ends, start)
        # One past last interval that could overlap or touch [start, end): starts[i] <= end
        hi = bisect_right(starts, end)

        if lo == hi:
            if lo == len(starts):
                starts.append(start)
                ends.append(end)
            else:
                starts.insert(lo, start)
                ends.insert(lo, end)
            self._total += end - start
            return

        new_start = start if start < starts[lo] else starts[lo]
        new_end = end if end > ends[hi - 1] else ends[hi - 1]

        if hi - lo == 1:
            old_len = ends[lo] - starts[lo]
            new_len = new_end - new_start
            if new_len != old_len:
                starts[lo] = new_start
                ends[lo] = new_end
                self._total += new_len - old_len
            return

        removed_total = 0
        for i in range(lo, hi):
            removed_total += ends[i] - starts[i]

        starts[lo:hi] = [new_start]
        ends[lo:hi] = [new_end]
        self._total += (new_end - new_start) - removed_total

    def remove(self, start: int, end: int) -> None:
        """Remove half-open interval [start, end), splitting intervals when needed."""
        if end <= start:
            return

        starts = self._starts
        ends = self._ends

        # First interval strictly overlapping [start, end): ends[i] > start
        lo = bisect_right(ends, start)
        # One past last interval strictly overlapping [start, end): starts[i] < end
        hi = bisect_left(starts, end)

        if lo == hi:
            return

        rep_starts: list[int] = []
        rep_ends: list[int] = []
        kept_total = 0

        if starts[lo] < start:
            rep_starts.append(starts[lo])
            rep_ends.append(start)
            kept_total += start - starts[lo]

        if ends[hi - 1] > end:
            rep_starts.append(end)
            rep_ends.append(ends[hi - 1])
            kept_total += ends[hi - 1] - end

        removed_total = 0
        for i in range(lo, hi):
            removed_total += ends[i] - starts[i]

        count = hi - lo
        rep_len = len(rep_starts)
        if count == rep_len == 1:
            starts[lo] = rep_starts[0]
            ends[lo] = rep_ends[0]
        elif count == rep_len == 2:
            starts[lo] = rep_starts[0]
            ends[lo] = rep_ends[0]
            starts[lo + 1] = rep_starts[1]
            ends[lo + 1] = rep_ends[1]
        else:
            starts[lo:hi] = rep_starts
            ends[lo:hi] = rep_ends

        self._total += kept_total - removed_total

    def __contains__(self, x: object) -> bool:
        if isinstance(x, int):
            val = x
        elif isinstance(x, float):
            if not x.is_integer():
                return False
            val = int(x)
        else:
            return False

        idx = bisect_right(self._starts, val) - 1
        return idx >= 0 and val < self._ends[idx]

    def __len__(self) -> int:
        return len(self._starts)

    def total(self) -> int:
        """Return total number of integers covered by this set."""
        return self._total

    def __iter__(self) -> Iterator[tuple[int, int]]:
        return zip(self._starts, self._ends)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        return self._starts == other._starts and self._ends == other._ends

    def __or__(self, other: IntervalSet) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented

        s1, e1 = self._starts, self._ends
        s2, e2 = other._starts, other._ends
        n, m = len(s1), len(s2)

        if n == 0:
            return IntervalSet._from_raw(s2.copy(), e2.copy(), other._total)
        if m == 0:
            return IntervalSet._from_raw(s1.copy(), e1.copy(), self._total)

        res_s: list[int] = []
        res_e: list[int] = []
        total = 0
        i = j = 0

        if s1[0] <= s2[0]:
            cur_s, cur_e = s1[0], e1[0]
            i = 1
        else:
            cur_s, cur_e = s2[0], e2[0]
            j = 1

        while i < n or j < m:
            if j == m or (i < n and s1[i] <= s2[j]):
                ns, ne = s1[i], e1[i]
                i += 1
            else:
                ns, ne = s2[j], e2[j]
                j += 1

            if ns <= cur_e:
                if ne > cur_e:
                    cur_e = ne
            else:
                res_s.append(cur_s)
                res_e.append(cur_e)
                total += cur_e - cur_s
                cur_s, cur_e = ns, ne

        res_s.append(cur_s)
        res_e.append(cur_e)
        total += cur_e - cur_s
        return IntervalSet._from_raw(res_s, res_e, total)

    def __and__(self, other: IntervalSet) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented

        s1, e1 = self._starts, self._ends
        s2, e2 = other._starts, other._ends
        n, m = len(s1), len(s2)

        res_s: list[int] = []
        res_e: list[int] = []
        total = 0
        i = j = 0

        while i < n and j < m:
            lo = s1[i] if s1[i] > s2[j] else s2[j]
            hi = e1[i] if e1[i] < e2[j] else e2[j]
            if lo < hi:
                res_s.append(lo)
                res_e.append(hi)
                total += hi - lo
            if e1[i] < e2[j]:
                i += 1
            else:
                j += 1

        return IntervalSet._from_raw(res_s, res_e, total)

    def __sub__(self, other: IntervalSet) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented

        s1, e1 = self._starts, self._ends
        s2, e2 = other._starts, other._ends
        n, m = len(s1), len(s2)

        if n == 0:
            return IntervalSet._from_raw([], [], 0)
        if m == 0:
            return IntervalSet._from_raw(s1.copy(), e1.copy(), self._total)

        res_s: list[int] = []
        res_e: list[int] = []
        total = 0
        j = 0

        for i in range(n):
            cur_s = s1[i]
            cur_e = e1[i]

            while j < m and e2[j] <= cur_s:
                j += 1

            while j < m and s2[j] < cur_e:
                if s2[j] > cur_s:
                    res_s.append(cur_s)
                    res_e.append(s2[j])
                    total += s2[j] - cur_s
                if e2[j] >= cur_e:
                    cur_s = cur_e
                    break
                cur_s = e2[j]
                j += 1

            if cur_s < cur_e:
                res_s.append(cur_s)
                res_e.append(cur_e)
                total += cur_e - cur_s

        return IntervalSet._from_raw(res_s, res_e, total)

    def gaps(self, lo: int, hi: int) -> list[tuple[int, int]]:
        """Return list of uncovered (start, end) intervals inside [lo, hi)."""
        if hi <= lo:
            return []

        starts = self._starts
        ends = self._ends

        start_idx = bisect_right(ends, lo)
        end_idx = bisect_left(starts, hi)

        result: list[tuple[int, int]] = []
        cur = lo
        for i in range(start_idx, end_idx):
            s = starts[i]
            if s > cur:
                result.append((cur, s))
            e = ends[i]
            if e > cur:
                cur = e

        if cur < hi:
            result.append((cur, hi))

        return result

    def __repr__(self) -> str:
        return f"IntervalSet({list(self)!r})"
