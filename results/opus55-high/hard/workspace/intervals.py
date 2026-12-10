"""Set of integers stored as sorted, disjoint, half-open intervals."""
from bisect import bisect_left, bisect_right


class IntervalSet:
    def __init__(self, intervals=()):
        self._starts = []
        self._ends = []
        for s, e in intervals:
            self.add(s, e)

    def add(self, start, end):
        if end <= start:
            return
        # first interval whose end >= start (touching merges)
        i = bisect_left(self._ends, start)
        # last interval whose start <= end
        j = bisect_right(self._starts, end)
        if i < j:
            start = min(start, self._starts[i])
            end = max(end, self._ends[j - 1])
        self._starts[i:j] = [start]
        self._ends[i:j] = [end]

    def remove(self, start, end):
        if end <= start:
            return
        # intervals overlapping [start, end): end > start and start < end
        i = bisect_right(self._ends, start)
        j = bisect_left(self._starts, end)
        if i >= j:
            return
        new_s, new_e = [], []
        if self._starts[i] < start:
            new_s.append(self._starts[i]); new_e.append(start)
        if self._ends[j - 1] > end:
            new_s.append(end); new_e.append(self._ends[j - 1])
        self._starts[i:j] = new_s
        self._ends[i:j] = new_e

    def __contains__(self, x):
        i = bisect_right(self._starts, x) - 1
        return i >= 0 and x < self._ends[i]

    def __len__(self):
        return len(self._starts)

    def total(self):
        return sum(e - s for s, e in self)

    def __iter__(self):
        return iter(list(zip(self._starts, self._ends)))

    def __eq__(self, other):
        if not isinstance(other, IntervalSet):
            return NotImplemented
        return self._starts == other._starts and self._ends == other._ends

    def __repr__(self):
        return f"IntervalSet({list(self)!r})"

    def copy(self):
        r = IntervalSet()
        r._starts = self._starts[:]
        r._ends = self._ends[:]
        return r

    def __or__(self, other):
        r = self.copy()
        for s, e in other:
            r.add(s, e)
        return r

    def __sub__(self, other):
        r = self.copy()
        for s, e in other:
            r.remove(s, e)
        return r

    def __and__(self, other):
        a, b = list(self), list(other)
        out, i, j = IntervalSet(), 0, 0
        while i < len(a) and j < len(b):
            s = max(a[i][0], b[j][0])
            e = min(a[i][1], b[j][1])
            if s < e:
                out._starts.append(s); out._ends.append(e)
            if a[i][1] < b[j][1]:
                i += 1
            else:
                j += 1
        return out

    def gaps(self, lo, hi):
        if hi <= lo:
            return []
        res, cur = [], lo
        i = bisect_right(self._ends, lo)
        while i < len(self._starts) and self._starts[i] < hi:
            if self._starts[i] > cur:
                res.append((cur, self._starts[i]))
            cur = max(cur, self._ends[i])
            i += 1
        if cur < hi:
            res.append((cur, hi))
        return res
