"""A set of integers stored as sorted, disjoint, half-open intervals [start, end)."""

from bisect import bisect_left, bisect_right


class IntervalSet:
    """Set of integers represented as sorted, disjoint, non-touching intervals.

    Internally kept as two parallel sorted lists ``_starts`` and ``_ends`` so that
    lookups use ``bisect`` in O(log n) and updates splice only the k touched
    intervals.
    """

    __slots__ = ("_starts", "_ends")

    def __init__(self, intervals=()):
        self._starts = []
        self._ends = []
        for start, end in intervals:
            self.add(start, end)

    @classmethod
    def _from_sorted(cls, starts, ends):
        obj = cls()
        obj._starts = starts
        obj._ends = ends
        return obj

    def add(self, start, end):
        if end <= start:
            return
        starts, ends = self._starts, self._ends
        # First interval whose end >= start (overlaps or touches on the left).
        i = bisect_left(ends, start)
        # One past the last interval whose start <= end (overlaps or touches on the right).
        j = bisect_right(starts, end, lo=i)
        if i < j:
            start = min(start, starts[i])
            end = max(end, ends[j - 1])
        starts[i:j] = [start]
        ends[i:j] = [end]

    def remove(self, start, end):
        if end <= start:
            return
        starts, ends = self._starts, self._ends
        # First interval whose end > start (actually overlaps).
        i = bisect_right(ends, start)
        # One past the last interval whose start < end.
        j = bisect_left(starts, end, lo=i)
        if i >= j:
            return
        new_starts = []
        new_ends = []
        if starts[i] < start:
            new_starts.append(starts[i])
            new_ends.append(start)
        if ends[j - 1] > end:
            new_starts.append(end)
            new_ends.append(ends[j - 1])
        starts[i:j] = new_starts
        ends[i:j] = new_ends

    def __contains__(self, x):
        i = bisect_right(self._starts, x) - 1
        return i >= 0 and x < self._ends[i]

    def __len__(self):
        return len(self._starts)

    def total(self):
        return sum(e - s for s, e in zip(self._starts, self._ends))

    def __iter__(self):
        return zip(self._starts, self._ends)

    def __bool__(self):
        return bool(self._starts)

    def __eq__(self, other):
        if not isinstance(other, IntervalSet):
            return NotImplemented
        return self._starts == other._starts and self._ends == other._ends

    __hash__ = None

    def __repr__(self):
        return f"IntervalSet({list(self)!r})"

    def copy(self):
        return self._from_sorted(list(self._starts), list(self._ends))

    def __or__(self, other):
        if not isinstance(other, IntervalSet):
            return NotImplemented
        merged = sorted(list(self) + list(other))
        starts, ends = [], []
        for s, e in merged:
            if ends and s <= ends[-1]:
                if e > ends[-1]:
                    ends[-1] = e
            else:
                starts.append(s)
                ends.append(e)
        return self._from_sorted(starts, ends)

    def __and__(self, other):
        if not isinstance(other, IntervalSet):
            return NotImplemented
        a_s, a_e, b_s, b_e = self._starts, self._ends, other._starts, other._ends
        starts, ends = [], []
        i = j = 0
        while i < len(a_s) and j < len(b_s):
            lo = max(a_s[i], b_s[j])
            hi = min(a_e[i], b_e[j])
            if lo < hi:
                starts.append(lo)
                ends.append(hi)
            if a_e[i] < b_e[j]:
                i += 1
            else:
                j += 1
        return self._from_sorted(starts, ends)

    def __sub__(self, other):
        if not isinstance(other, IntervalSet):
            return NotImplemented
        b_s, b_e = other._starts, other._ends
        starts, ends = [], []
        j = 0
        for s, e in self:
            while j < len(b_s) and b_e[j] <= s:
                j += 1
            cur = s
            k = j
            while k < len(b_s) and b_s[k] < e:
                if b_s[k] > cur:
                    starts.append(cur)
                    ends.append(b_s[k])
                cur = max(cur, b_e[k])
                if b_e[k] >= e:
                    break
                k += 1
            if cur < e:
                starts.append(cur)
                ends.append(e)
            j = k
        return self._from_sorted(starts, ends)

    def gaps(self, lo, hi):
        """Return uncovered (start, end) intervals within [lo, hi)."""
        if hi <= lo:
            return []
        starts, ends = self._starts, self._ends
        result = []
        cur = lo
        i = bisect_right(ends, lo)
        while i < len(starts) and starts[i] < hi:
            if starts[i] > cur:
                result.append((cur, starts[i]))
            cur = max(cur, ends[i])
            i += 1
        if cur < hi:
            result.append((cur, hi))
        return result
