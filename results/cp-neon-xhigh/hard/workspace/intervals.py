"""Sorted, disjoint, half-open integer interval set backed by a B+ tree using bisect."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator
from operator import itemgetter
from typing import ClassVar


class _Leaf:
    """Leaf node holding parallel sorted lists of half-open interval starts and ends."""

    __slots__ = ("starts", "ends", "total")
    height: ClassVar[int] = 0

    def __init__(self, starts: list[int], ends: list[int], total: int) -> None:
        self.starts = starts
        self.ends = ends
        self.total = total

    @property
    def count(self) -> int:
        return len(self.starts)

    @property
    def max_start(self) -> int:
        return self.starts[-1]

    @property
    def max_end(self) -> int:
        return self.ends[-1]


class _Internal:
    """Internal B+ tree node routing via each child's maximum start and end."""

    __slots__ = ("children", "max_starts", "max_ends", "count", "total", "height")

    def __init__(
        self,
        children: list[_Leaf | _Internal],
        max_starts: list[int],
        max_ends: list[int],
        count: int,
        total: int,
        height: int,
    ) -> None:
        self.children = children
        self.max_starts = max_starts
        self.max_ends = max_ends
        self.count = count
        self.total = total
        self.height = height

    @property
    def max_start(self) -> int:
        return self.max_starts[-1]

    @property
    def max_end(self) -> int:
        return self.max_ends[-1]


_Node = _Leaf | _Internal


def _min_start(node: _Node) -> int:
    while isinstance(node, _Internal):
        node = node.children[0]
    return node.starts[0]


def _clone_node(node: _Node) -> _Node:
    if isinstance(node, _Leaf):
        return _Leaf(node.starts.copy(), node.ends.copy(), node.total)
    return _Internal(
        [_clone_node(c) for c in node.children],
        node.max_starts.copy(),
        node.max_ends.copy(),
        node.count,
        node.total,
        node.height,
    )


class IntervalSet:
    """A mutable set of integers stored as sorted, disjoint, non-touching [start, end) intervals."""

    __slots__ = ("_root",)

    _MIN_DEG: ClassVar[int] = 64
    _MAX_DEG: ClassVar[int] = 128

    def __init__(self, intervals: Iterable[tuple[int, int]] | None = None) -> None:
        if intervals is None:
            self._root: _Node = _Leaf([], [], 0)
            return
        if isinstance(intervals, IntervalSet):
            if (
                type(self)._MIN_DEG == type(intervals)._MIN_DEG
                and type(self)._MAX_DEG == type(intervals)._MAX_DEG
            ):
                self._root = _clone_node(intervals._root)
            else:
                starts: list[int] = []
                ends: list[int] = []
                for s, e in intervals:
                    starts.append(s)
                    ends.append(e)
                self._root = self._build_canonical(starts, ends)
            return

        valid = [(s, e) for s, e in intervals if s < e]
        if not valid:
            self._root = _Leaf([], [], 0)
            return
        valid.sort(key=itemgetter(0))
        starts = []
        ends = []
        cur_s, cur_e = valid[0]
        for s, e in valid[1:]:
            if s <= cur_e:
                if e > cur_e:
                    cur_e = e
            else:
                starts.append(cur_s)
                ends.append(cur_e)
                cur_s, cur_e = s, e
        starts.append(cur_s)
        ends.append(cur_e)
        self._root = self._build_canonical(starts, ends)

    @classmethod
    def _from_canonical(cls, starts: list[int], ends: list[int]) -> IntervalSet:
        obj = cls.__new__(cls)
        obj._root = cls._build_canonical(starts, ends)
        return obj

    @classmethod
    def _build_canonical(cls, starts: list[int], ends: list[int]) -> _Node:
        n = len(starts)
        max_deg = cls._MAX_DEG
        min_deg = cls._MIN_DEG
        if n == 0:
            return _Leaf([], [], 0)
        if n <= max_deg:
            tot = 0
            for i in range(n):
                tot += ends[i] - starts[i]
            return _Leaf(starts, ends, tot)

        # Chunk size targets ~75% full so future inserts/deletes rarely split/underflow immediately.
        chunk = (3 * min_deg) // 2
        slices = cls._partition_sizes(n, min_deg, max_deg, chunk)
        level: list[_Node] = []
        pos = 0
        for sz in slices:
            s_slice = starts[pos : pos + sz]
            e_slice = ends[pos : pos + sz]
            tot = 0
            for i in range(sz):
                tot += e_slice[i] - s_slice[i]
            level.append(_Leaf(s_slice, e_slice, tot))
            pos += sz

        height = 1
        while len(level) > 1:
            k = len(level)
            if k <= max_deg:
                return _Internal(
                    level,
                    [c.max_start for c in level],
                    [c.max_end for c in level],
                    sum(c.count for c in level),
                    sum(c.total for c in level),
                    height,
                )
            p_slices = cls._partition_sizes(k, min_deg, max_deg, chunk)
            next_level: list[_Node] = []
            pos = 0
            for sz in p_slices:
                children = level[pos : pos + sz]
                next_level.append(
                    _Internal(
                        children,
                        [c.max_start for c in children],
                        [c.max_end for c in children],
                        sum(c.count for c in children),
                        sum(c.total for c in children),
                        height,
                    )
                )
                pos += sz
            level = next_level
            height += 1
        return level[0]

    @staticmethod
    def _partition_sizes(total: int, min_deg: int, max_deg: int, chunk: int) -> list[int]:
        """Split total > max_deg items into chunk sizes all within [min_deg, max_deg]."""
        full, rem = divmod(total, chunk)
        sizes = [chunk] * full
        if rem == 0:
            return sizes
        if rem >= min_deg:
            sizes.append(rem)
            return sizes
        combined = sizes.pop() + rem
        if combined <= max_deg:
            sizes.append(combined)
        else:
            half = combined // 2
            sizes.append(half)
            sizes.append(combined - half)
        return sizes

    # ------------------------------------------------------------------
    # Core mutations: add / remove
    # ------------------------------------------------------------------

    def add(self, start: int, end: int) -> None:
        """Add half-open interval [start, end), merging overlapping or touching intervals."""
        if end <= start:
            return
        root = self._root
        if root.count == 0:
            self._root = _Leaf([start], [end], end - start)
            return

        # Fast path: descend while the affected range stays inside a single child.
        path: list[tuple[_Internal, int]] = []
        node: _Node = root
        while isinstance(node, _Internal):
            i_lo = bisect_left(node.max_ends, start)
            i_hi = bisect_right(node.max_starts, end)
            n = len(node.children)
            if i_lo == i_hi:
                cidx = i_lo if i_lo < n else n - 1
            elif i_lo == n - 1:
                cidx = n - 1
            else:
                self._add_split_join(start, end)
                return
            path.append((node, cidx))
            node = node.children[cidx]

        starts = node.starts
        ends = node.ends
        lo = bisect_left(ends, start)
        hi = bisect_right(starts, end)

        if hi == lo + 1 and starts[lo] <= start and end <= ends[lo]:
            return

        if lo < hi:
            new_s = start if start < starts[lo] else starts[lo]
            new_e = end if end > ends[hi - 1] else ends[hi - 1]
        else:
            new_s = start
            new_e = end

        removed_cnt = hi - lo
        new_len = len(starts) - removed_cnt + 1
        if path and new_len < self._MIN_DEG:
            self._add_split_join(start, end)
            return

        removed_total = 0
        for k in range(lo, hi):
            removed_total += ends[k] - starts[k]
        delta_count = 1 - removed_cnt
        delta_total = (new_e - new_s) - removed_total
        starts[lo:hi] = [new_s]
        ends[lo:hi] = [new_e]
        node.total += delta_total
        self._finish_leaf_mutation(node, path, delta_count, delta_total)

    def remove(self, start: int, end: int) -> None:
        """Remove half-open interval [start, end), splitting intervals when needed."""
        if end <= start or self._root.count == 0:
            return

        path: list[tuple[_Internal, int]] = []
        node: _Node = self._root
        while isinstance(node, _Internal):
            i_lo = bisect_right(node.max_ends, start)
            n = len(node.children)
            if i_lo == n:
                return
            i_hi = bisect_left(node.max_starts, end)
            if i_lo == i_hi:
                cidx = i_lo
            elif i_lo == n - 1:
                cidx = n - 1
            else:
                self._remove_split_join(start, end)
                return
            path.append((node, cidx))
            node = node.children[cidx]

        starts = node.starts
        ends = node.ends
        lo = bisect_right(ends, start)
        hi = bisect_left(starts, end)
        if lo == hi:
            return

        rem_s: list[int] = []
        rem_e: list[int] = []
        rem_total = 0
        if starts[lo] < start:
            rem_s.append(starts[lo])
            rem_e.append(start)
            rem_total += start - starts[lo]
        if ends[hi - 1] > end:
            rem_s.append(end)
            rem_e.append(ends[hi - 1])
            rem_total += ends[hi - 1] - end

        removed_cnt = hi - lo
        new_len = len(starts) - removed_cnt + len(rem_s)
        if path and new_len < self._MIN_DEG:
            self._remove_split_join(start, end)
            return

        removed_total = 0
        for k in range(lo, hi):
            removed_total += ends[k] - starts[k]
        delta_count = len(rem_s) - removed_cnt
        delta_total = rem_total - removed_total
        starts[lo:hi] = rem_s
        ends[lo:hi] = rem_e
        node.total += delta_total
        self._finish_leaf_mutation(node, path, delta_count, delta_total)

    def _finish_leaf_mutation(
        self,
        leaf: _Leaf,
        path: list[tuple[_Internal, int]],
        delta_count: int,
        delta_total: int,
    ) -> None:
        max_deg = self._MAX_DEG
        if len(leaf.starts) <= max_deg:
            child: _Node = leaf
            for parent, idx in reversed(path):
                parent.count += delta_count
                parent.total += delta_total
                parent.max_starts[idx] = child.max_start
                parent.max_ends[idx] = child.max_end
                child = parent
            return

        m = self._MIN_DEG
        r_starts = leaf.starts[m:]
        r_ends = leaf.ends[m:]
        del leaf.starts[m:]
        del leaf.ends[m:]
        r_total = 0
        for i in range(len(r_starts)):
            r_total += r_ends[i] - r_starts[i]
        leaf.total -= r_total

        left: _Node = leaf
        right: _Node = _Leaf(r_starts, r_ends, r_total)

        for i in range(len(path) - 1, -1, -1):
            parent, idx = path[i]
            parent.max_starts[idx] = left.max_start
            parent.max_ends[idx] = left.max_end
            parent.children.insert(idx + 1, right)
            parent.max_starts.insert(idx + 1, right.max_start)
            parent.max_ends.insert(idx + 1, right.max_end)
            parent.count += delta_count
            parent.total += delta_total

            if len(parent.children) <= max_deg:
                child = parent
                for j in range(i - 1, -1, -1):
                    anc, aidx = path[j]
                    anc.count += delta_count
                    anc.total += delta_total
                    anc.max_starts[aidx] = child.max_start
                    anc.max_ends[aidx] = child.max_end
                    child = anc
                return

            right = self._split_internal(parent)
            left = parent

        self._root = _Internal(
            [left, right],
            [left.max_start, right.max_start],
            [left.max_end, right.max_end],
            left.count + right.count,
            left.total + right.total,
            left.height + 1,
        )

    def _add_split_join(self, start: int, end: int) -> None:
        left, rest = self._split(self._root, start, use_starts=False, inclusive_left=False)
        mid, right = self._split(rest, end, use_starts=True, inclusive_left=True)
        if mid.count > 0:
            ms = _min_start(mid)
            merged_s = start if start < ms else ms
            me = mid.max_end
            merged_e = end if end > me else me
        else:
            merged_s = start
            merged_e = end
        new_leaf = _Leaf([merged_s], [merged_e], merged_e - merged_s)
        self._root = self._join(self._join(left, new_leaf), right)

    def _remove_split_join(self, start: int, end: int) -> None:
        left, rest = self._split(self._root, start, use_starts=False, inclusive_left=True)
        if rest.count == 0:
            self._root = left
            return
        mid, right = self._split(rest, end, use_starts=True, inclusive_left=False)
        if mid.count == 0:
            self._root = self._join(left, right)
            return

        rem_s: list[int] = []
        rem_e: list[int] = []
        rem_total = 0
        first_s = _min_start(mid)
        if first_s < start:
            rem_s.append(first_s)
            rem_e.append(start)
            rem_total += start - first_s
        last_e = mid.max_end
        if last_e > end:
            rem_s.append(end)
            rem_e.append(last_e)
            rem_total += last_e - end

        if rem_s:
            mid_leaf = _Leaf(rem_s, rem_e, rem_total)
            self._root = self._join(self._join(left, mid_leaf), right)
        else:
            self._root = self._join(left, right)

    # ------------------------------------------------------------------
    # B+ tree split & join (O(log n) worst-case)
    # ------------------------------------------------------------------

    def _split_internal(self, node: _Internal) -> _Internal:
        m = self._MIN_DEG
        r_children = node.children[m:]
        r_max_s = node.max_starts[m:]
        r_max_e = node.max_ends[m:]
        del node.children[m:]
        del node.max_starts[m:]
        del node.max_ends[m:]
        r_count = 0
        r_total = 0
        for c in r_children:
            r_count += c.count
            r_total += c.total
        node.count -= r_count
        node.total -= r_total
        return _Internal(r_children, r_max_s, r_max_e, r_count, r_total, node.height)

    def _merge_same_height(self, a: _Node, b: _Node) -> tuple[_Node, _Node | None]:
        max_deg = self._MAX_DEG
        if isinstance(a, _Leaf):
            assert isinstance(b, _Leaf)
            total_len = len(a.starts) + len(b.starts)
            if total_len <= max_deg:
                a.starts.extend(b.starts)
                a.ends.extend(b.ends)
                a.total += b.total
                return a, None
            all_s = a.starts + b.starts
            all_e = a.ends + b.ends
            mid = total_len // 2
            l_s = all_s[:mid]
            r_s = all_s[mid:]
            l_e = all_e[:mid]
            r_e = all_e[mid:]
            r_tot = 0
            for i in range(len(r_s)):
                r_tot += r_e[i] - r_s[i]
            l_tot = a.total + b.total - r_tot
            return _Leaf(l_s, l_e, l_tot), _Leaf(r_s, r_e, r_tot)

        assert isinstance(b, _Internal)
        total_len = len(a.children) + len(b.children)
        if total_len <= max_deg:
            a.children.extend(b.children)
            a.max_starts.extend(b.max_starts)
            a.max_ends.extend(b.max_ends)
            a.count += b.count
            a.total += b.total
            return a, None
        all_c = a.children + b.children
        all_ms = a.max_starts + b.max_starts
        all_me = a.max_ends + b.max_ends
        mid = total_len // 2
        r_c = all_c[mid:]
        r_cnt = 0
        r_tot = 0
        for c in r_c:
            r_cnt += c.count
            r_tot += c.total
        l_cnt = a.count + b.count - r_cnt
        l_tot = a.total + b.total - r_tot
        return (
            _Internal(all_c[:mid], all_ms[:mid], all_me[:mid], l_cnt, l_tot, a.height),
            _Internal(r_c, all_ms[mid:], all_me[mid:], r_cnt, r_tot, a.height),
        )

    def _attach_right(
        self, node: _Internal, right: _Node, r_count: int, r_total: int
    ) -> _Internal | None:
        if node.height == right.height + 1:
            merged, extra = self._merge_same_height(node.children[-1], right)
            node.children[-1] = merged
            node.max_starts[-1] = merged.max_start
            node.max_ends[-1] = merged.max_end
            node.count += r_count
            node.total += r_total
            if extra is not None:
                node.children.append(extra)
                node.max_starts.append(extra.max_start)
                node.max_ends.append(extra.max_end)
        else:
            last = node.children[-1]
            assert isinstance(last, _Internal)
            extra = self._attach_right(last, right, r_count, r_total)
            node.max_starts[-1] = last.max_start
            node.max_ends[-1] = last.max_end
            node.count += r_count
            node.total += r_total
            if extra is not None:
                node.children.append(extra)
                node.max_starts.append(extra.max_start)
                node.max_ends.append(extra.max_end)

        if len(node.children) <= self._MAX_DEG:
            return None
        return self._split_internal(node)

    def _attach_left(
        self, node: _Internal, left: _Node, l_count: int, l_total: int
    ) -> _Internal | None:
        if node.height == left.height + 1:
            merged, extra = self._merge_same_height(left, node.children[0])
            node.children[0] = merged
            node.max_starts[0] = merged.max_start
            node.max_ends[0] = merged.max_end
            node.count += l_count
            node.total += l_total
            if extra is not None:
                node.children.insert(1, extra)
                node.max_starts.insert(1, extra.max_start)
                node.max_ends.insert(1, extra.max_end)
        else:
            first = node.children[0]
            assert isinstance(first, _Internal)
            extra = self._attach_left(first, left, l_count, l_total)
            node.max_starts[0] = first.max_start
            node.max_ends[0] = first.max_end
            node.count += l_count
            node.total += l_total
            if extra is not None:
                node.children.insert(1, extra)
                node.max_starts.insert(1, extra.max_start)
                node.max_ends.insert(1, extra.max_end)

        if len(node.children) <= self._MAX_DEG:
            return None
        return self._split_internal(node)

    def _join(self, left: _Node, right: _Node) -> _Node:
        if left.count == 0:
            return right
        if right.count == 0:
            return left
        if left.height == right.height:
            merged, extra = self._merge_same_height(left, right)
            if extra is None:
                return merged
            return _Internal(
                [merged, extra],
                [merged.max_start, extra.max_start],
                [merged.max_end, extra.max_end],
                merged.count + extra.count,
                merged.total + extra.total,
                merged.height + 1,
            )
        if left.height > right.height:
            assert isinstance(left, _Internal)
            extra = self._attach_right(left, right, right.count, right.total)
            if extra is None:
                return left
            return _Internal(
                [left, extra],
                [left.max_start, extra.max_start],
                [left.max_end, extra.max_end],
                left.count + extra.count,
                left.total + extra.total,
                left.height + 1,
            )
        assert isinstance(right, _Internal)
        extra = self._attach_left(right, left, left.count, left.total)
        if extra is None:
            return right
        return _Internal(
            [right, extra],
            [right.max_start, extra.max_start],
            [right.max_end, extra.max_end],
            right.count + extra.count,
            right.total + extra.total,
            right.height + 1,
        )

    def _split(
        self, node: _Node, key: int, *, use_starts: bool, inclusive_left: bool
    ) -> tuple[_Node, _Node]:
        if isinstance(node, _Leaf):
            if not node.starts:
                return node, _Leaf([], [], 0)
            arr = node.starts if use_starts else node.ends
            idx = bisect_right(arr, key) if inclusive_left else bisect_left(arr, key)
            if idx == 0:
                return _Leaf([], [], 0), node
            if idx == len(arr):
                return node, _Leaf([], [], 0)
            l_s = node.starts[:idx]
            l_e = node.ends[:idx]
            r_s = node.starts[idx:]
            r_e = node.ends[idx:]
            if idx <= len(r_s):
                l_tot = 0
                for i in range(idx):
                    l_tot += l_e[i] - l_s[i]
                r_tot = node.total - l_tot
            else:
                r_tot = 0
                for i in range(len(r_s)):
                    r_tot += r_e[i] - r_s[i]
                l_tot = node.total - r_tot
            return _Leaf(l_s, l_e, l_tot), _Leaf(r_s, r_e, r_tot)

        arr = node.max_starts if use_starts else node.max_ends
        idx = bisect_right(arr, key) if inclusive_left else bisect_left(arr, key)
        n = len(node.children)
        if idx == n:
            return node, _Leaf([], [], 0)

        mid_left, mid_right = self._split(
            node.children[idx], key, use_starts=use_starts, inclusive_left=inclusive_left
        )
        if idx == 0 and mid_left.count == 0:
            return mid_left, node
        if idx == n - 1 and mid_right.count == 0:
            return node, mid_right

        if idx == 0:
            left_prefix: _Node = _Leaf([], [], 0)
        elif idx == 1:
            left_prefix = node.children[0]
        else:
            l_c = node.children[:idx]
            left_prefix = _Internal(
                l_c,
                node.max_starts[:idx],
                node.max_ends[:idx],
                sum(c.count for c in l_c),
                sum(c.total for c in l_c),
                node.height,
            )

        rem = n - (idx + 1)
        if rem == 0:
            right_suffix: _Node = _Leaf([], [], 0)
        elif rem == 1:
            right_suffix = node.children[-1]
        else:
            r_c = node.children[idx + 1 :]
            right_suffix = _Internal(
                r_c,
                node.max_starts[idx + 1 :],
                node.max_ends[idx + 1 :],
                sum(c.count for c in r_c),
                sum(c.total for c in r_c),
                node.height,
            )

        return self._join(left_prefix, mid_left), self._join(mid_right, right_suffix)

    # ------------------------------------------------------------------
    # Queries: contains, len, total, iter, gaps, eq, repr
    # ------------------------------------------------------------------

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
        while isinstance(node, _Internal):
            idx = bisect_right(node.max_ends, val)
            if idx == len(node.children):
                return False
            node = node.children[idx]
        idx = bisect_right(node.ends, val)
        return idx < len(node.starts) and node.starts[idx] <= val

    def __len__(self) -> int:
        return self._root.count

    def total(self) -> int:
        """Return total number of integers covered by this IntervalSet."""
        return self._root.total

    def __iter__(self) -> Iterator[tuple[int, int]]:
        root = self._root
        if root.count == 0:
            return
        if isinstance(root, _Leaf):
            yield from zip(root.starts, root.ends)
            return
        stack: list[tuple[_Internal, int]] = [(root, 0)]
        while stack:
            node, idx = stack[-1]
            if idx >= len(node.children):
                stack.pop()
                continue
            stack[-1] = (node, idx + 1)
            child = node.children[idx]
            if isinstance(child, _Leaf):
                yield from zip(child.starts, child.ends)
            else:
                stack.append((child, 0))

    def _iter_from_end_gt(self, lo: int) -> Iterator[tuple[int, int]]:
        """Yield intervals starting from the first interval with end > lo."""
        root = self._root
        if root.count == 0:
            return
        if isinstance(root, _Leaf):
            idx = bisect_right(root.ends, lo)
            starts = root.starts
            ends = root.ends
            for i in range(idx, len(starts)):
                yield (starts[i], ends[i])
            return

        stack: list[tuple[_Internal, int]] = []
        node: _Node = root
        while isinstance(node, _Internal):
            cidx = bisect_right(node.max_ends, lo)
            if cidx == len(node.children):
                return
            stack.append((node, cidx + 1))
            node = node.children[cidx]

        idx = bisect_right(node.ends, lo)
        starts = node.starts
        ends = node.ends
        for i in range(idx, len(starts)):
            yield (starts[i], ends[i])

        while stack:
            parent, pidx = stack[-1]
            if pidx >= len(parent.children):
                stack.pop()
                continue
            stack[-1] = (parent, pidx + 1)
            child = parent.children[pidx]
            if isinstance(child, _Leaf):
                yield from zip(child.starts, child.ends)
            else:
                stack.append((child, 0))

    def gaps(self, lo: int, hi: int) -> list[tuple[int, int]]:
        """Return list of uncovered (start, end) intervals inside [lo, hi)."""
        if hi <= lo:
            return []
        result: list[tuple[int, int]] = []
        cur = lo
        for start, end in self._iter_from_end_gt(lo):
            if start >= hi:
                break
            if start > cur:
                result.append((cur, start))
            if end >= hi:
                return result
            cur = end
        if cur < hi:
            result.append((cur, hi))
        return result

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        if self is other:
            return True
        if self._root.count != other._root.count or self._root.total != other._root.total:
            return False
        return all(a == b for a, b in zip(self, other))

    def __repr__(self) -> str:
        return f"{type(self).__name__}({list(self)!r})"

    def copy(self) -> IntervalSet:
        """Return a shallow copy of this IntervalSet."""
        return type(self)(self)

    # ------------------------------------------------------------------
    # Set operations: |, &, - (all return NEW IntervalSets, O(n + m))
    # ------------------------------------------------------------------

    def __or__(self, other: object) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        cls = type(self)
        if self is other or other._root.count == 0:
            return cls(self)
        if self._root.count == 0:
            return cls(other)

        it_a = iter(self)
        it_b = iter(other)
        a = next(it_a, None)
        b = next(it_b, None)

        starts: list[int] = []
        ends: list[int] = []
        assert a is not None and b is not None
        if a[0] <= b[0]:
            cur_s, cur_e = a
            a = next(it_a, None)
        else:
            cur_s, cur_e = b
            b = next(it_b, None)

        while a is not None or b is not None:
            if b is None or (a is not None and a[0] <= b[0]):
                ns, ne = a  # type: ignore[misc]
                a = next(it_a, None)
            else:
                ns, ne = b
                b = next(it_b, None)
            if ns <= cur_e:
                if ne > cur_e:
                    cur_e = ne
            else:
                starts.append(cur_s)
                ends.append(cur_e)
                cur_s, cur_e = ns, ne

        starts.append(cur_s)
        ends.append(cur_e)
        return cls._from_canonical(starts, ends)

    def __and__(self, other: object) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        cls = type(self)
        if self is other:
            return cls(self)
        if self._root.count == 0 or other._root.count == 0:
            return cls()
        if (
            self._root.max_end <= _min_start(other._root)
            or other._root.max_end <= _min_start(self._root)
        ):
            return cls()

        it_a = iter(self)
        it_b = iter(other)
        a = next(it_a, None)
        b = next(it_b, None)

        starts: list[int] = []
        ends: list[int] = []
        while a is not None and b is not None:
            sa, ea = a
            sb, eb = b
            lo = sa if sa > sb else sb
            hi = ea if ea < eb else eb
            if lo < hi:
                starts.append(lo)
                ends.append(hi)
            if ea < eb:
                a = next(it_a, None)
            elif eb < ea:
                b = next(it_b, None)
            else:
                a = next(it_a, None)
                b = next(it_b, None)

        return cls._from_canonical(starts, ends)

    def __sub__(self, other: object) -> IntervalSet:
        if not isinstance(other, IntervalSet):
            return NotImplemented
        cls = type(self)
        if self is other or self._root.count == 0:
            return cls()
        if other._root.count == 0:
            return cls(self)
        if (
            self._root.max_end <= _min_start(other._root)
            or other._root.max_end <= _min_start(self._root)
        ):
            return cls(self)

        it_b = iter(other)
        b = next(it_b, None)
        starts: list[int] = []
        ends: list[int] = []

        for sa, ea in self:
            while b is not None and b[1] <= sa:
                b = next(it_b, None)
            cur = sa
            while b is not None and b[0] < ea:
                sb, eb = b
                if sb > cur:
                    starts.append(cur)
                    ends.append(sb)
                if eb >= ea:
                    cur = ea
                    break
                cur = eb
                b = next(it_b, None)
            if cur < ea:
                starts.append(cur)
                ends.append(ea)

        return cls._from_canonical(starts, ends)
