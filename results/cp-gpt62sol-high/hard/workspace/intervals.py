"""Sets of integers represented by half-open intervals."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator
from heapq import merge
from itertools import islice
from operator import itemgetter

_Interval = tuple[int, int]
_BLOCK_SIZE = 32
_start = itemgetter(0)


class _Leaf:
    __slots__ = ("items", "first", "last", "size", "total")
    height = 1

    def __init__(self, items: tuple[_Interval, ...]) -> None:
        self.items = items
        self.first = items[0][0]
        self.last = items[-1]
        self.size = len(items)
        self.total = sum(end - start for start, end in items)


class _Branch:
    __slots__ = ("left", "right", "height", "first", "last", "size", "total")

    def __init__(self, left: _Tree, right: _Tree) -> None:
        self.left, self.right = left, right
        self.height = 1 + max(left.height, right.height)
        self.first, self.last = left.first, right.last
        self.size = left.size + right.size
        self.total = left.total + right.total


_Tree = _Leaf | _Branch


def _balance(left: _Tree, right: _Tree) -> _Tree:
    if left.height > right.height + 1:
        assert isinstance(left, _Branch)
        outer, inner = left.left, left.right
        if outer.height >= inner.height:
            return _Branch(outer, _Branch(inner, right))
        assert isinstance(inner, _Branch)
        return _Branch(_Branch(outer, inner.left), _Branch(inner.right, right))
    if right.height > left.height + 1:
        assert isinstance(right, _Branch)
        inner, outer = right.left, right.right
        if outer.height >= inner.height:
            return _Branch(_Branch(left, inner), outer)
        assert isinstance(inner, _Branch)
        return _Branch(_Branch(left, inner.left), _Branch(inner.right, outer))
    return _Branch(left, right)


def _concat(left: _Tree, right: _Tree) -> _Tree:
    # Join down the taller spine; untouched subtrees are reused.
    if left.height > right.height + 1:
        assert isinstance(left, _Branch)
        return _balance(left.left, _concat(left.right, right))
    if right.height > left.height + 1:
        assert isinstance(right, _Branch)
        return _balance(_concat(left, right.left), right.right)
    if isinstance(left, _Leaf) and isinstance(right, _Leaf):
        if left.size + right.size <= _BLOCK_SIZE:
            return _Leaf(left.items + right.items)
    return _Branch(left, right)


def _join(left: _Tree | None, right: _Tree | None) -> _Tree | None:
    if left is None or right is None:
        return right if left is None else left
    return _concat(left, right)


def _split(node: _Tree | None, start: int) -> tuple[_Tree | None, _Tree | None]:
    """Partition by interval start, with equal starts on the right."""
    if node is None or start <= node.first:
        return None, node
    if start > node.last[0]:
        return node, None
    if isinstance(node, _Leaf):
        i = bisect_left(node.items, start, key=_start)
        return _Leaf(node.items[:i]), _Leaf(node.items[i:])
    if start < node.right.first:
        left, middle = _split(node.left, start)
        return left, _join(middle, node.right)
    if start == node.right.first:
        return node.left, node.right
    middle, right = _split(node.right, start)
    return _join(node.left, middle), right


def _iterate(node: _Tree | None, lo: int | None = None) -> Iterator[_Interval]:
    stack = [] if node is None else [node]
    while stack:
        node = stack.pop()
        if lo is not None and node.last[1] <= lo:
            continue
        if isinstance(node, _Branch):
            stack.append(node.right)
            stack.append(node.left)
        elif lo is not None:
            i = bisect_right(node.items, lo, key=_start)
            if i and node.items[i - 1][1] > lo:
                i -= 1
            yield from node.items[i:]
            lo = None
        else:
            yield from node.items


def _coalesce(intervals: Iterable[_Interval]) -> Iterator[_Interval]:
    pairs = iter(intervals)
    first = next(pairs, None)
    if first is None:
        return
    start, end = first
    for lo, hi in pairs:
        if lo > end:
            yield start, end
            start, end = lo, hi
        else:
            end = max(end, hi)
    yield start, end


def _intersect(left: Iterator[_Interval], right: Iterator[_Interval]) -> Iterator[_Interval]:
    a, b = next(left, None), next(right, None)
    while a is not None and b is not None:
        start, end = max(a[0], b[0]), min(a[1], b[1])
        if start < end:
            yield start, end
        if a[1] <= b[1]:
            a = next(left, None)
        else:
            b = next(right, None)


def _subtract(left: Iterator[_Interval], right: Iterator[_Interval]) -> Iterator[_Interval]:
    cut = next(right, None)
    for start, end in left:
        while cut is not None and cut[0] < end:
            if start < cut[0]:
                yield start, cut[0]
            start = max(start, cut[1])
            if start >= end:
                break
            cut = next(right, None)
        if start < end:
            yield start, end


class IntervalSet:
    """A set of integers stored as sorted, non-touching half-open ranges."""

    def __init__(self, intervals: Iterable[_Interval] = ()) -> None:
        self._root: _Tree | None = None
        for start, end in intervals:
            self.add(start, end)

    @staticmethod
    def _from_sorted(intervals: Iterable[_Interval]) -> IntervalSet:
        result = IntervalSet()
        pairs = iter(intervals)
        leaves = []
        while block := tuple(islice(pairs, _BLOCK_SIZE)):
            leaves.append(_Leaf(block))

        def build(lo: int, hi: int) -> _Tree:
            if hi - lo == 1:
                return leaves[lo]
            mid = (lo + hi) // 2
            return _Branch(build(lo, mid), build(mid, hi))

        if leaves:
            result._root = build(0, len(leaves))
        return result

    def add(self, start: int, end: int) -> None:
        if end <= start:
            return
        left, tail = _split(self._root, start)
        if left is not None and left.last[1] >= start:
            start, previous_end = left.last
            end = max(end, previous_end)
            left, _ = _split(left, start)
        # Starts at end also touch the new interval.
        covered, right = _split(tail, end + 1)
        if covered is not None:
            end = max(end, covered.last[1])
        self._root = _join(_join(left, _Leaf(((start, end),))), right)

    def remove(self, start: int, end: int) -> None:
        if end <= start:
            return
        left, tail = _split(self._root, start)
        removed, right = _split(tail, end)
        previous = left.last if left is not None else None
        if removed is None and (previous is None or previous[1] <= start):
            return
        if previous is not None and previous[1] > start:
            left, _ = _split(left, previous[0])
            left = _join(left, _Leaf(((previous[0], start),)))
        last = removed.last if removed is not None else previous
        if last is not None and last[1] > end:
            right = _join(_Leaf(((end, last[1]),)), right)
        self._root = _join(left, right)

    def __contains__(self, value: object) -> bool:
        if not isinstance(value, int) or self._root is None:
            return False
        node = self._root
        while isinstance(node, _Branch):
            node = node.left if value < node.right.first else node.right
        i = bisect_right(node.items, value, key=_start)
        return i > 0 and value < node.items[i - 1][1]

    def __len__(self) -> int:
        return 0 if self._root is None else self._root.size

    def total(self) -> int:
        """Return the number of covered integers."""
        return 0 if self._root is None else self._root.total

    def __iter__(self) -> Iterator[_Interval]:
        return _iterate(self._root)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        return len(self) == len(other) and all(a == b for a, b in zip(self, other))

    def __or__(self, other: IntervalSet) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        return self._from_sorted(_coalesce(merge(self, other)))

    def __and__(self, other: IntervalSet) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        return self._from_sorted(_intersect(iter(self), iter(other)))

    def __sub__(self, other: IntervalSet) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        return self._from_sorted(_subtract(iter(self), iter(other)))

    def gaps(self, lo: int, hi: int) -> list[_Interval]:
        """Return the uncovered ranges within [lo, hi)."""
        result = []
        if hi <= lo:
            return result
        for start, end in _iterate(self._root, lo):
            if start >= hi:
                break
            if lo < start:
                result.append((lo, start))
            lo = end
            if lo >= hi:
                return result
        result.append((lo, hi))
        return result
