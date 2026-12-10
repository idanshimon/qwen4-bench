"""IntervalSet: a set of integers stored as sorted, disjoint, half-open [start, end) intervals.

Stdlib only. Core operations are O(log n + k) via bisect.
"""

from bisect import bisect_left, bisect_right


class IntervalSet:
    __slots__ = ("_starts", "_ends")

    def __init__(self, intervals=()):
        self._starts = []
        self._ends = []
        if intervals:
            self._build(intervals)

    def _build(self, intervals):
        norm = sorted(
            (int(s), int(e)) for s, e in intervals if e > s
        )
        starts = []
        ends = []
        for s, e in norm:
            if starts and s <= ends[-1]:
                # touching or overlapping: merge
                if e > ends[-1]:
                    ends[-1] = e
            else:
                starts.append(s)
                ends.append(e)
        self._starts = starts
        self._ends = ends

    @classmethod
    def _from_lists(cls, starts, ends):
        obj = cls.__new__(cls)
        obj._starts = starts
        obj._ends = ends
        return obj

    def _normalize(self):
        """Merge any overlapping/touching intervals in place."""
        starts = self._starts
        ends = self._ends
        i = 1
        while i < len(starts):
            if starts[i] <= ends[i - 1]:
                # merge i into i-1
                if ends[i] > ends[i - 1]:
                    ends[i - 1] = ends[i]
                del starts[i]
                del ends[i]
            else:
                i += 1

    # -- mutation ---------------------------------------------------------

    def add(self, start, end):
        """Add [start, end). No-op if end <= start."""
        if end <= start:
            return
        starts, ends = self._starts, self._ends
        # Find first interval that could overlap OR touch the new range
        # (ends >= start, since touching intervals must merge)
        i = bisect_left(ends, start)
        j = bisect_left(starts, end)  # first interval with start >= end
        # j indexes intervals entirely after the new range; i indexes the
        # first interval that could touch/overlap.
        # Collect affected slice [i, j) and rebuild.
        new_starts = starts[:i]
        new_ends = ends[:i]
        lo = min(start, starts[i]) if i < j else start
        hi = max(end, ends[j - 1]) if i < j else end
        # Absorb any following intervals that now touch the merged range.
        while j < len(starts) and starts[j] <= hi:
            hi = ends[j] if ends[j] > hi else hi
            j += 1
        new_starts.append(lo)
        new_ends.append(hi)
        if j < len(starts):
            new_starts.extend(starts[j:])
            new_ends.extend(ends[j:])
        self._starts = new_starts
        self._ends = new_ends

    def remove(self, start, end):
        """Remove [start, end). No-op if end <= start. Splits as needed."""
        if end <= start:
            return
        starts, ends = self._starts, self._ends
        i = bisect_right(ends, start)   # first interval with end > start
        j = bisect_left(starts, end)    # first interval with start >= end
        if i >= j:
            return
        new_starts = starts[:i]
        new_ends = ends[:i]
        # Interval i may extend before the hole; interval j-1 may extend past it.
        if starts[i] < start:
            new_starts.append(starts[i])
            new_ends.append(start)
        if ends[j - 1] > end:
            new_starts.append(end)
            new_ends.append(ends[j - 1])
        if j < len(starts):
            new_starts.extend(starts[j:])
            new_ends.extend(ends[j:])
        self._starts = new_starts
        self._ends = new_ends

    def clear(self):
        self._starts = []
        self._ends = []

    # -- queries ----------------------------------------------------------

    def __contains__(self, x):
        starts = self._starts
        i = bisect_right(starts, x)
        return i > 0 and x < self._ends[i - 1]

    def __len__(self):
        return len(self._starts)

    def total(self):
        return sum(e - s for s, e in zip(self._starts, self._ends))

    def __iter__(self):
        return iter(
            (s, e) for s, e in zip(self._starts, self._ends)
        )

    def __eq__(self, other):
        if isinstance(other, IntervalSet):
            return self._starts == other._starts and self._ends == other._ends
        return NotImplemented

    def __hash__(self):
        return hash((tuple(self._starts), tuple(self._ends)))

    def __repr__(self):
        return f"IntervalSet({list(zip(self._starts, self._ends))!r})"

    # -- set algebra ------------------------------------------------------

    def union(self, other):
        """Return a NEW IntervalSet: s | t. Neither operand is modified."""
        starts = []
        ends = []
        a_s, a_e = self._starts, self._ends
        b_s, b_e = other._starts, other._ends
        i = j = 0
        while i < len(a_s) or j < len(b_s):
            if j >= len(b_s) or (i < len(a_s) and a_s[i] <= b_s[j]):
                s, e = a_s[i], a_e[i]
                i += 1
            else:
                s, e = b_s[j], b_e[j]
                j += 1
            if starts and s <= ends[-1]:
                if e > ends[-1]:
                    ends[-1] = e
            else:
                starts.append(s)
                ends.append(e)
        return IntervalSet._from_lists(starts, ends)

    def intersection(self, other):
        """Return a NEW IntervalSet: s & t. Neither operand is modified."""
        starts = []
        ends = []
        a_s, a_e = self._starts, self._ends
        b_s, b_e = other._starts, other._ends
        i = j = 0
        while i < len(a_s) and j < len(b_s):
            lo = max(a_s[i], b_s[j])
            hi = min(a_e[i], b_e[j])
            if lo < hi:
                starts.append(lo)
                ends.append(hi)
            # advance the interval that ends first
            if a_e[i] < b_e[j]:
                i += 1
            else:
                j += 1
        return IntervalSet._from_lists(starts, ends)

    def difference(self, other):
        """Return a NEW IntervalSet: s - t. Neither operand is modified."""
        starts = []
        ends = []
        a_s, a_e = self._starts, self._ends
        b_s, b_e = other._starts, other._ends
        i = j = 0
        while i < len(a_s):
            cur_s, cur_e = a_s[i], a_e[i]
            i += 1
            # skip b intervals entirely before cur_s
            while j < len(b_s) and b_e[j] <= cur_s:
                j += 1
            # subtract each b interval overlapping [cur_s, cur_e)
            while j < len(b_s) and b_s[j] < cur_e:
                hole_lo = cur_s if cur_s > b_s[j] else b_s[j]
                if hole_lo > cur_s:
                    starts.append(cur_s)
                    ends.append(hole_lo)
                if b_e[j] >= cur_e:
                    # hole covers the rest of this interval
                    cur_s = cur_e
                    break
                cur_s = b_e[j]  # tail piece after the hole
                j += 1
            if cur_s < cur_e:
                starts.append(cur_s)
                ends.append(cur_e)
        return IntervalSet._from_lists(starts, ends)

    __or__ = union
    __and__ = intersection
    __sub__ = difference

    def gaps(self, lo, hi):
        """List of uncovered (start, end) intervals inside [lo, hi)."""
        if hi <= lo:
            return []
        starts, ends = self._starts, self._ends
        i = bisect_right(ends, lo)  # first interval with end > lo
        result = []
        cur = lo
        while i < len(starts) and starts[i] < hi:
            s = starts[i]
            e = ends[i]
            if s > cur:
                result.append((cur, s if s < hi else hi))
                if s >= hi:
                    return result
            cur = e if e > cur else cur
            if cur >= hi:
                break
            i += 1
        if cur < hi:
            result.append((cur, hi))
        return result