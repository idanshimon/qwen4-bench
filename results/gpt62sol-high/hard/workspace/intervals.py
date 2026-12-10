"""Sets of integers represented by sorted, disjoint half-open intervals."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Iterator
from operator import and_, or_


_LEAF_CAPACITY = 32


class _Leaf:
    __slots__ = ("points", "size", "last", "span")
    height = 1

    def __init__(self, points: tuple[int, ...]):
        self.points = points
        self.size = len(points)
        self.last = points[-1]
        self.span = sum(points[1::2]) - sum(points[::2])


class _Branch:
    __slots__ = ("left", "right", "height", "size", "last", "span")

    def __init__(self, left: _Node, right: _Node):
        self.left, self.right = left, right
        self.height = 1 + max(left.height, right.height)
        self.size = left.size + right.size
        self.last = right.last
        # An odd prefix flips the signs of the following endpoints.
        self.span = left.span + (-right.span if left.size % 2 else right.span)


_Node = _Leaf | _Branch


def _rebalance(left: _Node, right: _Node) -> _Branch:
    """Restore AVL balance after one child grows by at most one level."""
    if left.height > right.height + 1:
        assert isinstance(left, _Branch)
        if left.left.height >= left.right.height:
            return _Branch(left.left, _Branch(left.right, right))
        middle = left.right
        assert isinstance(middle, _Branch)
        return _Branch(_Branch(left.left, middle.left), _Branch(middle.right, right))
    if right.height > left.height + 1:
        assert isinstance(right, _Branch)
        if right.right.height >= right.left.height:
            return _Branch(_Branch(left, right.left), right.right)
        middle = right.left
        assert isinstance(middle, _Branch)
        return _Branch(_Branch(left, middle.left), _Branch(middle.right, right.right))
    return _Branch(left, right)


def _join_nonempty(left: _Node, right: _Node) -> _Node:
    if left.height > right.height + 1:
        assert isinstance(left, _Branch)
        return _rebalance(left.left, _join_nonempty(left.right, right))
    if right.height > left.height + 1:
        assert isinstance(right, _Branch)
        return _rebalance(_join_nonempty(left, right.left), right.right)
    if isinstance(left, _Leaf) and isinstance(right, _Leaf):
        if left.size + right.size <= _LEAF_CAPACITY:
            return _Leaf(left.points + right.points)
    return _Branch(left, right)


def _join(left: _Node | None, right: _Node | None) -> _Node | None:
    if left is None:
        return right
    if right is None:
        return left
    return _join_nonempty(left, right)


def _split(node: _Node | None, cut: int) -> tuple[_Node | None, _Node | None]:
    """Partition into endpoints < cut and endpoints >= cut."""
    if node is None or node.last < cut:
        return node, None
    if isinstance(node, _Leaf):
        i = bisect_left(node.points, cut)
        if i == 0:
            return None, node
        return _Leaf(node.points[:i]), _Leaf(node.points[i:])
    # Joining along the search path costs O(height) in total: each join
    # descends only the height difference between the trees being joined.
    if cut <= node.left.last:
        before, after = _split(node.left, cut)
        if before is None:
            return None, node
        return before, _join(after, node.right)
    before, after = _split(node.right, cut)
    if before is None:
        return node.left, node.right
    return _join(node.left, before), after


def _endpoints(node: _Node | None, after: int | None = None) -> Iterator[int]:
    if node is None or (after is not None and node.last <= after):
        return
    if isinstance(node, _Leaf):
        i = 0 if after is None else bisect_right(node.points, after)
        yield from node.points[i:]
    else:
        yield from _endpoints(node.left, after)
        yield from _endpoints(node.right, after)


def _build(points: list[int], lo: int, hi: int) -> _Node | None:
    if lo == hi:
        return None
    if hi - lo <= _LEAF_CAPACITY:
        return _Leaf(tuple(points[lo:hi]))
    mid = (lo + hi) // 2
    return _join(_build(points, lo, mid), _build(points, mid, hi))


class IntervalSet:
    """A set of integers, stored as strictly increasing alternating endpoints.

    The endpoints live in bounded-size leaves of an AVL tree. Bisect searches
    the leaves without requiring shifts in a flat list. Range updates split and
    rejoin only O(log n) tree nodes, plus O(k) to discard the replaced region.
    """

    def __init__(self, intervals: Iterable[tuple[int, int]] = ()):
        self._root: _Node | None = None
        for start, end in intervals:
            self.add(start, end)

    def _assign(self, start: int, end: int, covered: bool) -> None:
        if end <= start:
            return
        before, rest = _split(self._root, start)
        _, after = _split(rest, end + 1)  # Include end itself in the replaced region.
        # Keep each boundary only if coverage changes there. The complete tree
        # has even size, so either prefix or suffix parity gives the old state.
        boundaries = []
        if (before is not None and before.size % 2 == 1) != covered:
            boundaries.append(start)
        if (after is not None and after.size % 2 == 1) != covered:
            boundaries.append(end)
        middle = _Leaf(tuple(boundaries)) if boundaries else None
        self._root = _join(_join(before, middle), after)

    def add(self, start: int, end: int) -> None:
        """Add [start, end), merging overlapping or touching intervals."""
        self._assign(start, end, True)

    def remove(self, start: int, end: int) -> None:
        """Remove [start, end), splitting an interval if necessary."""
        self._assign(start, end, False)

    def __contains__(self, value: object) -> bool:
        if not isinstance(value, int) or self._root is None:
            return False
        node = self._root
        count = 0
        while isinstance(node, _Branch):
            if value < node.left.last:
                node = node.left
            else:
                count += node.left.size
                node = node.right
        return (count + bisect_right(node.points, value)) % 2 == 1

    def __len__(self) -> int:
        """Return the number of disjoint intervals."""
        return self._root.size // 2 if self._root is not None else 0

    def total(self) -> int:
        """Return the number of covered integers."""
        return self._root.span if self._root is not None else 0

    def __iter__(self) -> Iterator[tuple[int, int]]:
        points = _endpoints(self._root)
        return zip(points, points)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        return self._root is other._root or (
            len(self) == len(other) and all(a == b for a, b in zip(self, other))
        )

    def _combine(self, other: object, op: Callable[[bool, bool], bool]) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        left, right = _endpoints(self._root), _endpoints(other._root)
        a, b = next(left, None), next(right, None)
        in_left = in_right = covered = False
        result = []
        while a is not None or b is not None:
            if b is None or (a is not None and a < b):
                point, a = a, next(left, None)
                in_left = not in_left
            elif a is None or b < a:
                point, b = b, next(right, None)
                in_right = not in_right
            else:
                # Apply simultaneous changes together, so touching intervals
                # do not introduce a spurious gap or a zero-length interval.
                point, a, b = a, next(left, None), next(right, None)
                in_left, in_right = not in_left, not in_right
            new_coverage = op(in_left, in_right)
            if new_coverage != covered:
                result.append(point)
                covered = new_coverage
        answer = IntervalSet()
        answer._root = _build(result, 0, len(result))
        return answer

    def __or__(self, other: object) -> IntervalSet:
        return self._combine(other, or_)

    def __and__(self, other: object) -> IntervalSet:
        return self._combine(other, and_)

    def __sub__(self, other: object) -> IntervalSet:
        return self._combine(other, lambda left, right: left and not right)

    def gaps(self, lo: int, hi: int) -> list[tuple[int, int]]:
        """Return the uncovered intervals within [lo, hi), in ascending order."""
        if hi <= lo:
            return []
        result = []
        gap_start = None if lo in self else lo
        for point in _endpoints(self._root, after=lo):
            if point >= hi:
                break
            if gap_start is None:
                gap_start = point
            else:
                result.append((gap_start, point))
                gap_start = None
        if gap_start is not None:
            result.append((gap_start, hi))
        return result
