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
        # intervals with end >= start and start <= end touch/overlap
        i = bisect_left(self._ends, start)
        j = bisect_right(self._starts, end)
        if i < j:
            start = min(start, self._starts[i])
            end = max(end, self._ends[j - 1])
        self._starts[i:j] = [start]
        self._ends[i:j] = [end]

    def remove(self, start, end):
        if end <= start:
            return
        # intervals with end > start and start < end overlap
        i = bisect_right(self._ends, start)
        j = bisect_left(self._starts, end)
        if i >= j:
            return
        ns, ne = [], []
        if self._starts[i] < start:
            ns.append(self._starts[i]); ne.append(start)
        if self._ends[j - 1] > end:
            ns.append(end); ne.append(self._ends[j - 1])
        self._starts[i:j] = ns
        self._ends[i:j] = ne

    def __contains__(self, x):
        i = bisect_right(self._starts, x) - 1
        return i >= 0 and x < self._ends[i]

    def __len__(self):
        return len(self._starts)

    def total(self):
        return sum(e - s for s, e in zip(self._starts, self._ends))

    def __iter__(self):
        return iter(list(zip(self._starts, self._ends)))

    def __eq__(self, other):
        if not isinstance(other, IntervalSet):
            return NotImplemented
        return self._starts == other._starts and self._ends == other._ends

    __hash__ = None

    def __repr__(self):
        return f"IntervalSet({list(self)!r})"

    def copy(self):
        n = IntervalSet()
        n._starts = self._starts[:]
        n._ends = self._ends[:]
        return n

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
        r = IntervalSet()
        a, b = list(self), list(other)
        i = j = 0
        while i < len(a) and j < len(b):
            s = max(a[i][0], b[j][0])
            e = min(a[i][1], b[j][1])
            if s < e:
                r._starts.append(s); r._ends.append(e)
            if a[i][1] < b[j][1]:
                i += 1
            else:
                j += 1
        return r

    def gaps(self, lo, hi):
        if hi <= lo:
            return []
        clip = IntervalSet([(lo, hi)]) - self
        return list(clip)
