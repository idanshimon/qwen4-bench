import os, sys, random, importlib, pytest
sys.path.insert(0, os.environ["WS"])
iv = importlib.import_module("intervals")
S = iv.IntervalSet

def model_of(s):
    out = set()
    for a, b in s: out |= set(range(a, b))
    return out

def canon(s):
    L = list(s)
    return all(L[i][0] < L[i][1] for i in range(len(L))) and all(L[i][1] < L[i+1][0] for i in range(len(L)-1))

def test_R1_merge_touch():
    s = S(); s.add(1,3); s.add(3,5); assert list(s) == [(1,5)]
    s.add(10,12); s.add(4,11); assert list(s) == [(1,12)]
def test_R2_split():
    s = S(); s.add(0,10); s.remove(3,5); assert list(s) == [(0,3),(5,10)]
    s.remove(-5,1); s.remove(9,20); assert list(s) == [(1,3),(5,9)]
def test_R3_noop():
    s = S(); s.add(5,5); s.add(7,3); assert list(s) == []
    s.add(0,4); s.remove(3,1); s.remove(2,2); assert list(s) == [(0,4)]
def test_R4_len_contains_total():
    s = S(); s.add(0,3); s.add(10,12)
    assert 0 in s and 2 in s and 3 not in s and 11 in s and 12 not in s and -1 not in s
    assert len(s) == 2 and s.total() == 5
def test_R5_eq_iter():
    a = S(); a.add(5,7); a.add(0,2); b = S(); b.add(0,1); b.add(1,2); b.add(5,7)
    assert list(a) == [(0,2),(5,7)] and a == b
    b.add(9,10); assert a != b
def _mk(rng):
    s = S()
    for _ in range(rng.randint(0, 8)):
        a = rng.randint(-20, 40); s.add(a, a + rng.randint(0, 10))
    return s
def test_R6_setops_pure():
    rng = random.Random(7)
    for _ in range(200):
        a, b = _mk(rng), _mk(rng); la, lb = list(a), list(b)
        u, i, d = a | b, a & b, a - b
        assert model_of(u) == model_of(a) | model_of(b)
        assert model_of(i) == model_of(a) & model_of(b)
        assert model_of(d) == model_of(a) - model_of(b)
        assert canon(u) and canon(i) and canon(d)
        assert list(a) == la and list(b) == lb
        assert u is not a and i is not a and d is not a
def test_R7_gaps():
    s = S(); s.add(2,4); s.add(6,8)
    assert s.gaps(0,10) == [(0,2),(4,6),(8,10)]
    assert s.gaps(3,7) == [(4,6)]
    assert s.gaps(2,4) == []
    assert S().gaps(1,3) == [(1,3)]
def test_R7b_random_vs_bruteforce():
    rng = random.Random(1)
    for _ in range(300):
        s = S(); m = set()
        for _ in range(rng.randint(1, 25)):
            a = rng.randint(-30, 60); b = a + rng.randint(-3, 15)
            if rng.random() < 0.6:
                s.add(a, b); m |= set(range(a, b))
            else:
                s.remove(a, b); m -= set(range(a, b))
            assert canon(s), list(s)
        assert model_of(s) == m and s.total() == len(m)
        for x in range(-35, 80): assert (x in s) == (x in m)
def test_R8_scales():
    import time
    s = S(); t = time.time()
    for k in range(40000): s.add(3*k, 3*k + 1)
    for k in range(0, 40000, 2): s.remove(3*k, 3*k + 1)
    hits = sum(1 for x in range(0, 120000, 7) if x in s)
    assert len(s) == 20000 and time.time() - t < 6.0
