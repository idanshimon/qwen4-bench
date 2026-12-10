"""IntervalSet: a set of integers stored as sorted, disjoint, half-open intervals.

All intervals are half-open: [start, end) contains integers start .. end-1.
An empty set contains no intervals.  Empty ranges (end <= start) are no-ops.

Complexity: add / remove / __contains__ are O(log n + k) where k is the
number of existing intervals touched by the operation (binary search via
`bisect` locates the starting interval in O(log n)).
"""

from bisect import bisect_right

__all__ = ["IntervalSet"]


class IntervalSet:
    __slots__ = ("_iv", "_ends")

    def __init__(self, intervals=None, items=None):
        # _iv is a list of [start, end) pairs: sorted by start, disjoint and
        # non-touching (no two intervals share or abut an endpoint).
        # _ends is a parallel list of the end values, kept sorted so that
        # binary search (bisect) can locate intervals in O(log n).
        self._iv = []
        self._ends = []
        if intervals:
            norm = sorted(
                (int(a), int(b)) for a, b in intervals if int(b) > int(a)
            )
            for a, b in norm:
                if self._iv and a <= self._ends[-1]:
                    self._iv[-1][1] = max(self._iv[-1][1], b)
                    self._ends[-1] = self._iv[-1][1]
                else:
                    self._iv.append([a, b])
                    self._ends.append(b)
        if items:
            for x in items:
                self.add(x, x + 1)

    # ------------------------------------------------------------------
    # internal helpers
    # ------------------------------------------------------------------
    def _index_for(self, start):
        """First interval whose end is strictly greater than `start`.

        Every interval before that index ends at or below `start`, so it
        cannot overlap [start, ...).  Intervals at/after it may or may not
        overlap; we scan forward until they stop overlapping.  Uses bisect
        on the parallel `_ends` list for O(log n).
        """
        return bisect_right(self._ends, start)

    # ------------------------------------------------------------------
    # R1: add
    # ------------------------------------------------------------------
    def add(self, start, end):
        """Add [start, end). Merges overlapping OR touching intervals."""
        start, end = int(start), int(end)
        if end <= start:  # R3: no-op
            return
        iv = self._iv
        ends = self._ends
        i = self._index_for(start)
        if i > 0 and ends[i - 1] >= start:
            # touches (or overlaps) the previous interval: absorb it
            i -= 1
        if i == len(iv):
            iv.append([start, end])
            ends.append(end)
            return
        if end < iv[i][0]:
            # strictly before interval i and not touching: insert before it
            iv.insert(i, [start, end])
            ends.insert(i, end)
            return
        # Overlaps or touches interval i: absorb the chain of intervals it
        # reaches (sorted and disjoint, so this scans exactly k items).
        j = i
        lo, hi = start, end
        while j < len(iv):
            a, b = iv[j]
            if a > hi:
                break
            if a < lo:
                lo = a
            if b > hi:
                hi = b
            j += 1
        iv[i] = [lo, hi]
        ends[i] = hi
        if j > i + 1:
            del iv[i + 1:j]
            del ends[i + 1:j]

    # ------------------------------------------------------------------
    # R2: remove
    # ------------------------------------------------------------------
    def remove(self, start, end):
        """Remove [start, end). Splits boundary intervals when needed."""
        start, end = int(start), int(end)
        if end <= start:  # R3: no-op
            return
        iv = self._iv
        ends = self._ends
        i = self._index_for(start)
        while i < len(iv):
            a, b = iv[i]
            if a >= end:
                break  # remaining intervals are entirely past the range
            # interval [a, b) has b > start (by construction of i) and
            # a < end, so it is affected by the removal
            left_end = b if b < start else start
            right_start = a if a > end else end
            if left_end > a:
                if right_start < b:
                    # split: keep [a, left_end), insert [right_start, b)
                    iv[i] = [a, left_end]
                    ends[i] = left_end
                    iv.insert(i + 1, [right_start, b])
                    ends.insert(i + 1, b)
                    i += 2
                else:
                    # trim right edge: keep [a, left_end)
                    iv[i] = [a, left_end]
                    ends[i] = left_end
                    i += 1
            elif right_start < b:
                # trim left edge (or keep right piece of a split): [right_start, b)
                iv[i] = [right_start, b]
                ends[i] = b
                i += 1
            else:
                # interval fully removed
                del iv[i]
                del ends[i]
                # do not advance i: the next interval shifted into this slot

    # ------------------------------------------------------------------
    # R4: membership / sizes
    # ------------------------------------------------------------------
    def __contains__(self, x):
        x = int(x)
        i = self._index_for(x)
        if i == len(self._iv):
            return False
        a, b = self._iv[i]
        return a <= x < b

    def __len__(self):
        return len(self._iv)

    def total(self):
        """Total count of covered integers."""
        return sum(b - a for a, b in self._iv)

    # ------------------------------------------------------------------
    # R5: iteration / equality / repr
    # ------------------------------------------------------------------
    def __iter__(self):
        return ((a, b) for a, b in self._iv)

    def __eq__(self, other):
        if not isinstance(other, IntervalSet):
            return NotImplemented
        return self._iv == other._iv

    def __hash__(self):
        return hash(tuple(map(tuple, self._iv)))

    def __repr__(self):
        return "IntervalSet({!r})".format([(a, b) for a, b in self._iv])

    # ------------------------------------------------------------------
    # R6: set algebra (always returns NEW objects)
    # ------------------------------------------------------------------
    def union(self, other):
        """Return a NEW IntervalSet with the union of both."""
        return self | other

    def __or__(self, other):
        if not isinstance(other, IntervalSet):
            return NotImplemented
        merged = [(a, b) for a, b in self._iv] + [(a, b) for a, b in other._iv]
        return IntervalSet(merged)

    def __and__(self, other):
        if not isinstance(other, IntervalSet):
            return NotImplemented
        out = []
        i = j = 0
        ai = self._iv
        bi = other._iv
        while i < len(ai) and j < len(bi):
            lo = max(ai[i][0], bi[j][0])
            hi = min(ai[i][1], bi[j][1])
            if lo < hi:
                out.append([lo, hi])
            if ai[i][1] < bi[j][1]:
                i += 1
            else:
                j += 1
        return IntervalSet(out)

    def __sub__(self, other):
        if not isinstance(other, IntervalSet):
            return NotImplemented
        result = IntervalSet([(a, b) for a, b in self._iv])
        for a, b in other._iv:
            if b > a:
                result.remove(a, b)
        return result

    # ------------------------------------------------------------------
    # R7: gaps
    # ------------------------------------------------------------------
    def gaps(self, lo, hi):
        """Uncovered integer intervals inside [lo, hi), ascending."""
        lo, hi = int(lo), int(hi)
        if hi <= lo:
            return []
        out = []
        cur = lo
        for a, b in self._iv:
            if b <= lo:
                continue
            if a >= hi:
                break
            if a > cur:
                out.append((cur, min(a, hi)))
            cur = max(cur, b)
            if cur >= hi:
                break
        if cur < hi:
            out.append((cur, hi))
        return out

    # ------------------------------------------------------------------
    # convenience
    # ------------------------------------------------------------------
    def copy(self):
        return IntervalSet(self._iv)

    def __bool__(self):
        return bool(self._iv)
