"""Disjoint half-open integer interval set backed by a bisect-based B+ tree."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from typing import Iterable, Iterator

_MIN_LEAF = 32
_MAX_LEAF = 64
_MIN_INTERNAL = 32
_MAX_INTERNAL = 64


class _Leaf:
    __slots__ = ("starts", "ends", "total")
    is_leaf = True
    height = 0

    def __init__(
        self,
        starts: list[int] | None = None,
        ends: list[int] | None = None,
        total: int | None = None,
    ) -> None:
        self.starts: list[int] = [] if starts is None else starts
        self.ends: list[int] = [] if ends is None else ends
        if total is None:
            self.total: int = sum(e - s for s, e in zip(self.starts, self.ends))
        else:
            self.total = total

    @property
    def count(self) -> int:
        return len(self.starts)

    @property
    def min_key(self) -> int:
        return self.starts[0]


class _Internal:
    __slots__ = ("keys", "children", "height", "count", "total", "min_key")
    is_leaf = False

    def __init__(
        self,
        keys: list[int],
        children: list[_Leaf | _Internal],
        *,
        count: int | None = None,
        total: int | None = None,
    ) -> None:
        self.keys: list[int] = keys
        self.children: list[_Leaf | _Internal] = children
        self.height: int = children[0].height + 1
        self.min_key: int = children[0].min_key
        if count is None:
            self.count = sum(c.count for c in children)
        else:
            self.count = count
        if total is None:
            self.total = sum(c.total for c in children)
        else:
            self.total = total


_Node = _Leaf | _Internal


def _split_internal(node: _Internal) -> _Internal:
    mid = len(node.children) // 2
    right_children = node.children[mid:]
    right_keys = node.keys[mid:]
    del node.children[mid:]
    del node.keys[mid - 1 :]
    right = _Internal(right_keys, right_children)
    node.count -= right.count
    node.total -= right.total
    return right


def _make_root(children: list[_Node], keys: list[int]) -> _Node | None:
    if not children:
        return None
    if len(children) == 1:
        return children[0]
    return _Internal(keys, children)


def _join_right(
    node: _Internal, right: _Node, add_count: int, add_total: int
) -> _Internal | None:
    if node.height == right.height + 1:
        last = node.children[-1]
        if right.is_leaf:
            assert isinstance(last, _Leaf) and isinstance(right, _Leaf)
            if len(right.starts) < _MIN_LEAF:
                if len(last.starts) + len(right.starts) <= _MAX_LEAF:
                    last.starts.extend(right.starts)
                    last.ends.extend(right.ends)
                    last.total += add_total
                else:
                    all_s = last.starts + right.starts
                    all_e = last.ends + right.ends
                    mid = len(all_s) // 2
                    new_last = _Leaf(all_s[:mid], all_e[:mid])
                    new_right = _Leaf(all_s[mid:], all_e[mid:])
                    node.children[-1] = new_last
                    node.children.append(new_right)
                    node.keys.append(new_right.starts[0])
            else:
                node.children.append(right)
                node.keys.append(right.starts[0])
        else:
            assert isinstance(last, _Internal) and isinstance(right, _Internal)
            if len(right.children) < _MIN_INTERNAL:
                if len(last.children) + len(right.children) <= _MAX_INTERNAL:
                    last.keys.append(right.min_key)
                    last.keys.extend(right.keys)
                    last.children.extend(right.children)
                    last.count += add_count
                    last.total += add_total
                else:
                    all_c = last.children + right.children
                    all_k = last.keys + [right.min_key] + right.keys
                    mid = len(all_c) // 2
                    new_last = _Internal(all_k[: mid - 1], all_c[:mid])
                    new_right = _Internal(all_k[mid:], all_c[mid:])
                    node.children[-1] = new_last
                    node.children.append(new_right)
                    node.keys.append(new_right.min_key)
            else:
                node.children.append(right)
                node.keys.append(right.min_key)

        node.count += add_count
        node.total += add_total
        if len(node.children) > _MAX_INTERNAL:
            return _split_internal(node)
        return None

    last_child = node.children[-1]
    assert isinstance(last_child, _Internal)
    overflow = _join_right(last_child, right, add_count, add_total)
    node.count += add_count
    node.total += add_total
    if overflow is not None:
        node.children.append(overflow)
        node.keys.append(overflow.min_key)
        if len(node.children) > _MAX_INTERNAL:
            return _split_internal(node)
    return None


def _join_left(
    left: _Node, node: _Internal, add_count: int, add_total: int, left_min: int
) -> _Internal | None:
    if node.height == left.height + 1:
        first = node.children[0]
        if left.is_leaf:
            assert isinstance(first, _Leaf) and isinstance(left, _Leaf)
            if len(left.starts) < _MIN_LEAF:
                if len(left.starts) + len(first.starts) <= _MAX_LEAF:
                    first.starts[:0] = left.starts
                    first.ends[:0] = left.ends
                    first.total += add_total
                else:
                    all_s = left.starts + first.starts
                    all_e = left.ends + first.ends
                    mid = len(all_s) // 2
                    new_first = _Leaf(all_s[:mid], all_e[:mid])
                    new_second = _Leaf(all_s[mid:], all_e[mid:])
                    node.children[0] = new_first
                    node.children.insert(1, new_second)
                    node.keys.insert(0, new_second.starts[0])
            else:
                node.children.insert(0, left)
                node.keys.insert(0, first.starts[0])
        else:
            assert isinstance(first, _Internal) and isinstance(left, _Internal)
            if len(left.children) < _MIN_INTERNAL:
                if len(left.children) + len(first.children) <= _MAX_INTERNAL:
                    first.keys[:0] = left.keys + [first.min_key]
                    first.children[:0] = left.children
                    first.min_key = left_min
                    first.count += add_count
                    first.total += add_total
                else:
                    all_c = left.children + first.children
                    all_k = left.keys + [first.min_key] + first.keys
                    mid = len(all_c) // 2
                    new_first = _Internal(all_k[: mid - 1], all_c[:mid])
                    new_second = _Internal(all_k[mid:], all_c[mid:])
                    node.children[0] = new_first
                    node.children.insert(1, new_second)
                    node.keys.insert(0, new_second.min_key)
            else:
                node.children.insert(0, left)
                node.keys.insert(0, first.min_key)

        node.min_key = left_min
        node.count += add_count
        node.total += add_total
        if len(node.children) > _MAX_INTERNAL:
            return _split_internal(node)
        return None

    first_child = node.children[0]
    assert isinstance(first_child, _Internal)
    overflow = _join_left(left, first_child, add_count, add_total, left_min)
    node.min_key = left_min
    node.count += add_count
    node.total += add_total
    if overflow is not None:
        node.children.insert(1, overflow)
        node.keys.insert(0, overflow.min_key)
        if len(node.children) > _MAX_INTERNAL:
            return _split_internal(node)
    return None


def _join(left: _Node | None, right: _Node | None) -> _Node | None:
    if left is None:
        return right
    if right is None:
        return left

    if left.height == right.height:
        if left.is_leaf:
            assert isinstance(left, _Leaf) and isinstance(right, _Leaf)
            n_l, n_r = len(left.starts), len(right.starts)
            if n_l + n_r <= _MAX_LEAF:
                left.starts.extend(right.starts)
                left.ends.extend(right.ends)
                left.total += right.total
                return left
            if n_l < _MIN_LEAF or n_r < _MIN_LEAF:
                all_s = left.starts + right.starts
                all_e = left.ends + right.ends
                mid = (n_l + n_r) // 2
                left = _Leaf(all_s[:mid], all_e[:mid])
                right = _Leaf(all_s[mid:], all_e[mid:])
            return _Internal(
                [right.starts[0]],
                [left, right],
                count=left.count + right.count,
                total=left.total + right.total,
            )

        assert isinstance(left, _Internal) and isinstance(right, _Internal)
        n_l, n_r = len(left.children), len(right.children)
        if n_l + n_r <= _MAX_INTERNAL:
            left.keys.append(right.min_key)
            left.keys.extend(right.keys)
            left.children.extend(right.children)
            left.count += right.count
            left.total += right.total
            return left
        if n_l < _MIN_INTERNAL or n_r < _MIN_INTERNAL:
            all_c = left.children + right.children
            all_k = left.keys + [right.min_key] + right.keys
            mid = (n_l + n_r) // 2
            left = _Internal(all_k[: mid - 1], all_c[:mid])
            right = _Internal(all_k[mid:], all_c[mid:])
        return _Internal(
            [right.min_key],
            [left, right],
            count=left.count + right.count,
            total=left.total + right.total,
        )

    if left.height > right.height:
        assert isinstance(left, _Internal)
        overflow = _join_right(left, right, right.count, right.total)
        if overflow is not None:
            return _Internal(
                [overflow.min_key],
                [left, overflow],
                count=left.count + overflow.count,
                total=left.total + overflow.total,
            )
        return left

    assert isinstance(right, _Internal)
    overflow = _join_left(left, right, left.count, left.total, left.min_key)
    if overflow is not None:
        return _Internal(
            [overflow.min_key],
            [right, overflow],
            count=right.count + overflow.count,
            total=right.total + overflow.total,
        )
    return right


def _split(
    node: _Node | None, key: int, inclusive_left: bool
) -> tuple[_Node | None, _Node | None]:
    if node is None:
        return None, None
    if node.is_leaf:
        assert isinstance(node, _Leaf)
        idx = (
            bisect_right(node.starts, key)
            if inclusive_left
            else bisect_left(node.starts, key)
        )
        if idx == 0:
            return None, node
        if idx == len(node.starts):
            return node, None
        right = _Leaf(node.starts[idx:], node.ends[idx:])
        del node.starts[idx:]
        del node.ends[idx:]
        node.total -= right.total
        return node, right

    assert isinstance(node, _Internal)
    idx = (
        bisect_right(node.keys, key)
        if inclusive_left
        else bisect_left(node.keys, key)
    )
    left_sub, right_sub = _split(node.children[idx], key, inclusive_left)
    left_part = (
        _make_root(node.children[:idx], node.keys[: idx - 1]) if idx > 0 else None
    )
    right_part = (
        _make_root(node.children[idx + 1 :], node.keys[idx + 1 :])
        if idx + 1 < len(node.children)
        else None
    )
    return _join(left_part, left_sub), _join(right_sub, right_part)


def _insert_node(node: _Node, start: int, end: int) -> _Node | None:
    if node.is_leaf:
        assert isinstance(node, _Leaf)
        idx = bisect_left(node.starts, start)
        node.starts.insert(idx, start)
        node.ends.insert(idx, end)
        node.total += end - start
        if len(node.starts) > _MAX_LEAF:
            mid = len(node.starts) // 2
            right = _Leaf(node.starts[mid:], node.ends[mid:])
            del node.starts[mid:]
            del node.ends[mid:]
            node.total -= right.total
            return right
        return None

    assert isinstance(node, _Internal)
    idx = bisect_right(node.keys, start)
    child = node.children[idx]
    right = _insert_node(child, start, end)
    node.count += 1
    node.total += end - start
    if idx == 0 and start < node.min_key:
        node.min_key = start
    if right is not None:
        node.children.insert(idx + 1, right)
        node.keys.insert(idx, right.min_key)
        if len(node.children) > _MAX_INTERNAL:
            return _split_internal(node)
    return None


def _iter_node(node: _Node) -> Iterator[tuple[int, int]]:
    if node.is_leaf:
        assert isinstance(node, _Leaf)
        yield from zip(node.starts, node.ends)
    else:
        assert isinstance(node, _Internal)
        for child in node.children:
            yield from _iter_node(child)


def _iter_overlapping(node: _Node, lo: int, hi: int) -> Iterator[tuple[int, int]]:
    if node.is_leaf:
        assert isinstance(node, _Leaf)
        starts = node.starts
        ends = node.ends
        i = bisect_right(starts, lo) - 1
        if i < 0 or ends[i] <= lo:
            i += 1
        n = len(starts)
        while i < n and starts[i] < hi:
            yield (starts[i], ends[i])
            i += 1
        return

    assert isinstance(node, _Internal)
    c_lo = bisect_right(node.keys, lo)
    c_hi = bisect_left(node.keys, hi)
    for j in range(c_lo, c_hi + 1):
        yield from _iter_overlapping(node.children[j], lo, hi)


def _bulk_build(starts: list[int], ends: list[int]) -> _Node:
    n = len(starts)
    if n == 0:
        return _Leaf()
    if n <= _MAX_LEAF:
        return _Leaf(starts, ends)

    leaves: list[_Node] = []
    pos = 0
    while pos < n:
        rem = n - pos
        if rem <= _MAX_LEAF:
            chunk = rem
        elif rem < _MAX_LEAF + _MIN_LEAF:
            chunk = rem // 2
        else:
            chunk = _MAX_LEAF
        leaves.append(_Leaf(starts[pos : pos + chunk], ends[pos : pos + chunk]))
        pos += chunk

    level: list[_Node] = leaves
    while len(level) > 1:
        m = len(level)
        if m <= _MAX_INTERNAL:
            keys = [c.min_key for c in level[1:]]
            return _Internal(keys, level)
        next_level: list[_Node] = []
        pos = 0
        while pos < m:
            rem = m - pos
            if rem <= _MAX_INTERNAL:
                chunk = rem
            elif rem < _MAX_INTERNAL + _MIN_INTERNAL:
                chunk = rem // 2
            else:
                chunk = _MAX_INTERNAL
            group = level[pos : pos + chunk]
            keys = [c.min_key for c in group[1:]]
            next_level.append(_Internal(keys, group))
            pos += chunk
        level = next_level
    return level[0]


class IntervalSet:
    """Set of integers represented as sorted, disjoint, half-open intervals [start, end)."""

    __slots__ = ("_root",)

    def __init__(self, intervals: Iterable[tuple[int, int]] | None = None) -> None:
        self._root: _Node = _Leaf()
        if intervals is None:
            return
        if isinstance(intervals, IntervalSet):
            starts: list[int] = []
            ends: list[int] = []
            for s, e in intervals:
                starts.append(s)
                ends.append(e)
            self._root = _bulk_build(starts, ends)
        else:
            for start, end in intervals:
                self.add(start, end)

    @classmethod
    def _from_sorted_disjoint(cls, starts: list[int], ends: list[int]) -> IntervalSet:
        obj = cls.__new__(cls)
        obj._root = _bulk_build(starts, ends)
        return obj

    def _find_last_le(self, x: int) -> tuple[int, int] | None:
        node = self._root
        if node.count == 0:
            return None
        while not node.is_leaf:
            assert isinstance(node, _Internal)
            idx = bisect_right(node.keys, x)
            node = node.children[idx]
        assert isinstance(node, _Leaf)
        i = bisect_right(node.starts, x) - 1
        if i >= 0:
            return (node.starts[i], node.ends[i])
        return None

    def _find_last_lt(self, x: int) -> tuple[int, int] | None:
        node = self._root
        if node.count == 0:
            return None
        while not node.is_leaf:
            assert isinstance(node, _Internal)
            idx = bisect_left(node.keys, x)
            node = node.children[idx]
        assert isinstance(node, _Leaf)
        i = bisect_left(node.starts, x) - 1
        if i >= 0:
            return (node.starts[i], node.ends[i])
        return None

    def _insert_disjoint(self, start: int, end: int) -> None:
        right = _insert_node(self._root, start, end)
        if right is not None:
            self._root = _Internal(
                [right.min_key],
                [self._root, right],
                count=self._root.count + right.count,
                total=self._root.total + right.total,
            )

    def _delete_start_range(self, lo: int, hi: int, hi_inclusive: bool) -> None:
        if self._root.count == 0:
            return
        left, rest = _split(self._root, lo, inclusive_left=False)
        _, right = _split(rest, hi, inclusive_left=hi_inclusive)
        merged = _join(left, right)
        self._root = _Leaf() if merged is None else merged

    def add(self, start: int, end: int) -> None:
        """Add the half-open interval [start, end), merging overlapping or touching intervals."""
        if end <= start:
            return

        prev_iv = self._find_last_le(start)
        if prev_iv is not None and prev_iv[1] >= start:
            if prev_iv[1] >= end:
                return
            new_start = prev_iv[0]
            del_lo = prev_iv[0]
        else:
            new_start = start
            del_lo = start

        last_iv = self._find_last_le(end)
        if last_iv is not None and last_iv[0] >= del_lo:
            new_end = last_iv[1] if last_iv[1] > end else end
            self._delete_start_range(del_lo, end, hi_inclusive=True)
            self._insert_disjoint(new_start, new_end)
        else:
            self._insert_disjoint(start, end)

    def remove(self, start: int, end: int) -> None:
        """Remove the half-open interval [start, end), splitting intervals as needed."""
        if end <= start or self._root.count == 0:
            return

        prev_iv = self._find_last_le(start)
        if prev_iv is not None and prev_iv[1] > start:
            del_lo = prev_iv[0]
            left_rem = (prev_iv[0], start) if prev_iv[0] < start else None
        else:
            del_lo = start
            left_rem = None

        last_iv = self._find_last_lt(end)
        if last_iv is None or last_iv[0] < del_lo:
            return

        right_rem = (end, last_iv[1]) if last_iv[1] > end else None
        self._delete_start_range(del_lo, end, hi_inclusive=False)
        if left_rem is not None:
            self._insert_disjoint(left_rem[0], left_rem[1])
        if right_rem is not None:
            self._insert_disjoint(right_rem[0], right_rem[1])

    def __contains__(self, x: object) -> bool:
        if isinstance(x, int):
            val = x
        elif isinstance(x, float) and x.is_integer():
            val = int(x)
        else:
            return False

        node = self._root
        if node.count == 0:
            return False
        while not node.is_leaf:
            assert isinstance(node, _Internal)
            idx = bisect_right(node.keys, val)
            node = node.children[idx]
        assert isinstance(node, _Leaf)
        i = bisect_right(node.starts, val) - 1
        return i >= 0 and val < node.ends[i]

    def __len__(self) -> int:
        return self._root.count

    def total(self) -> int:
        """Return the total count of integers covered by this IntervalSet."""
        return self._root.total

    def __iter__(self) -> Iterator[tuple[int, int]]:
        if self._root.count == 0:
            return iter(())
        return _iter_node(self._root)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        if self is other:
            return True
        if len(self) != len(other) or self.total() != other.total():
            return False
        return all(a == b for a, b in zip(self, other))

    def __or__(self, other: object) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        starts: list[int] = []
        ends: list[int] = []
        it_a = iter(self)
        it_b = iter(other)
        a = next(it_a, None)
        b = next(it_b, None)

        while a is not None and b is not None:
            if a[0] <= b[0]:
                s, e = a
                a = next(it_a, None)
            else:
                s, e = b
                b = next(it_b, None)
            if ends and s <= ends[-1]:
                if e > ends[-1]:
                    ends[-1] = e
            else:
                starts.append(s)
                ends.append(e)

        rem_cur, rem_it = (a, it_a) if a is not None else (b, it_b)
        while rem_cur is not None:
            s, e = rem_cur
            if ends and s <= ends[-1]:
                if e > ends[-1]:
                    ends[-1] = e
            else:
                starts.append(s)
                ends.append(e)
            rem_cur = next(rem_it, None)

        return IntervalSet._from_sorted_disjoint(starts, ends)

    def __and__(self, other: object) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        starts: list[int] = []
        ends: list[int] = []
        it_a = iter(self)
        it_b = iter(other)
        a = next(it_a, None)
        b = next(it_b, None)

        while a is not None and b is not None:
            lo = a[0] if a[0] > b[0] else b[0]
            hi = a[1] if a[1] < b[1] else b[1]
            if lo < hi:
                starts.append(lo)
                ends.append(hi)
            if a[1] < b[1]:
                a = next(it_a, None)
            elif b[1] < a[1]:
                b = next(it_b, None)
            else:
                a = next(it_a, None)
                b = next(it_b, None)

        return IntervalSet._from_sorted_disjoint(starts, ends)

    def __sub__(self, other: object) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        starts: list[int] = []
        ends: list[int] = []
        it_b = iter(other)
        b = next(it_b, None)

        for s1, e1 in self:
            while b is not None and b[1] <= s1:
                b = next(it_b, None)
            cur = s1
            while b is not None and b[0] < e1:
                if b[0] > cur:
                    starts.append(cur)
                    ends.append(b[0])
                if b[1] >= e1:
                    cur = e1
                    break
                cur = b[1]
                b = next(it_b, None)
            if cur < e1:
                starts.append(cur)
                ends.append(e1)

        return IntervalSet._from_sorted_disjoint(starts, ends)

    def gaps(self, lo: int, hi: int) -> list[tuple[int, int]]:
        """Return uncovered half-open (start, end) intervals within [lo, hi)."""
        if hi <= lo:
            return []
        if self._root.count == 0:
            return [(lo, hi)]

        result: list[tuple[int, int]] = []
        cur = lo
        for s, e in _iter_overlapping(self._root, lo, hi):
            if s > cur:
                result.append((cur, s))
            if e > cur:
                cur = e
            if cur >= hi:
                break
        if cur < hi:
            result.append((cur, hi))
        return result

    def __repr__(self) -> str:
        if self._root.count == 0:
            return "IntervalSet()"
        return f"IntervalSet({list(self)!r})"
