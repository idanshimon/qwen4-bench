from bisect import bisect_left, bisect_right
class IntervalSet:
    def __init__(self, it=()):
        self._s, self._e = [], []
        for a, b in it: self.add(a, b)
    def add(self, a, b):
        if b <= a: return
        i = bisect_left(self._e, a); j = bisect_right(self._s, b)
        if i < j: a = min(a, self._s[i]); b = max(b, self._e[j-1])
        self._s[i:j] = [a]; self._e[i:j] = [b]
    def remove(self, a, b):
        if b <= a: return
        i = bisect_right(self._e, a); j = bisect_left(self._s, b)
        if i >= j: return
        ns, ne = [], []
        if self._s[i] < a: ns.append(self._s[i]); ne.append(a)
        if self._e[j-1] > b: ns.append(b); ne.append(self._e[j-1])
        self._s[i:j] = ns; self._e[i:j] = ne
    def __contains__(self, x):
        i = bisect_right(self._s, x) - 1
        return i >= 0 and x < self._e[i]
    def __len__(self): return len(self._s)
    def total(self): return sum(e - s for s, e in self)
    def __iter__(self): return iter(list(zip(self._s, self._e)))
    def __eq__(self, o): return isinstance(o, IntervalSet) and list(self) == list(o)
    def __or__(self, o): return IntervalSet(list(self) + list(o))
    def __sub__(self, o):
        r = IntervalSet(self)
        for a, b in o: r.remove(a, b)
        return r
    def __and__(self, o): return self - (self - o)
    def gaps(self, lo, hi):
        return list(IntervalSet([(lo, hi)]) - self)
