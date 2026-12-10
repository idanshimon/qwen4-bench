import json, os, subprocess, sys, importlib
import pytest

WS = os.environ["WS"]
sys.path.insert(0, WS)
kv = importlib.import_module("kvstore")

class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t

def mk(tmp_path, clock=None):
    p = tmp_path / "db.json"
    return (kv.KVStore(str(p), clock=clock) if clock else kv.KVStore(str(p))), p

@pytest.mark.req("R1")
def test_R1_set_get(tmp_path):
    s,_ = mk(tmp_path); s.set("a", {"x":[1,2]}); assert s.get("a") == {"x":[1,2]}; assert s.get("zz") is None; assert s.get("zz", 5) == 5
@pytest.mark.req("R2")
def test_R2_delete(tmp_path):
    s,_ = mk(tmp_path); s.set("a",1); assert s.delete("a") is True; assert s.delete("a") is False; assert s.get("a") is None
@pytest.mark.req("R3")
def test_R3_keys(tmp_path):
    s,_ = mk(tmp_path)
    for k in ["b2","a","b1","c"]: s.set(k,1)
    assert s.keys() == ["a","b1","b2","c"]; assert s.keys("b") == ["b1","b2"]
@pytest.mark.req("R4")
def test_R4_persist(tmp_path):
    s,p = mk(tmp_path); s.set("a",1); s2 = kv.KVStore(str(p)); assert s2.get("a") == 1
    assert kv.KVStore(str(tmp_path/"none.json")).keys() == []
@pytest.mark.req("R5")
def test_R5_atomic(tmp_path, monkeypatch):
    called = []
    real = os.replace
    def spy(a, b): called.append((str(a), str(b))); return real(a, b)
    monkeypatch.setattr(os, "replace", spy)
    s,p = mk(tmp_path); s.set("a",1)
    assert called and os.path.dirname(os.path.abspath(called[-1][0])) == os.path.dirname(os.path.abspath(str(p)))
@pytest.mark.req("R6")
def test_R6_ttl(tmp_path):
    c = Clock(); s,_ = mk(tmp_path, c); s.set("a",1,ttl=10); s.set("b",2)
    assert s.get("a") == 1; c.t += 11
    assert s.get("a") is None; assert s.keys() == ["b"]; assert s.delete("a") is False
@pytest.mark.req("R7")
def test_R7_clock(tmp_path, monkeypatch):
    import time
    c = Clock(); s,_ = mk(tmp_path, c); s.set("a",1,ttl=5)
    monkeypatch.setattr(time, "time", lambda: 10**12)
    assert s.get("a") == 1
@pytest.mark.req("R8")
def test_R8_purge(tmp_path):
    c = Clock(); s,p = mk(tmp_path, c); s.set("a",1,ttl=1); s.set("b",1,ttl=1); s.set("k",1)
    c.t += 5; assert s.purge() == 2
    raw = open(p).read(); assert '"a"' not in raw and '"b"' not in raw

def cli(ws, db, *args):
    r = subprocess.run([sys.executable, os.path.join(ws,"kvstore.py"), "--db", db, *args], capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout
@pytest.mark.req("R9")
def test_R9_db(tmp_path):
    db = str(tmp_path/"x.json"); assert cli(WS, db, "set", "a", "1")[0] == 0; assert os.path.exists(db)
@pytest.mark.req("R10")
def test_R10_set(tmp_path):
    db = str(tmp_path/"x.json")
    rc,out = cli(WS, db, "set", "a", '{"n": 3}'); assert rc == 0 and out == ""
    cli(WS, db, "set", "s", "hello")
    assert json.loads(cli(WS, db, "get", "a")[1]) == {"n":3}; assert json.loads(cli(WS, db, "get", "s")[1]) == "hello"
    assert cli(WS, db, "set", "t", "1", "--ttl", "100")[0] == 0
@pytest.mark.req("R11")
def test_R11_get(tmp_path):
    db = str(tmp_path/"x.json"); cli(WS, db, "set", "a", "[1,2]")
    rc,out = cli(WS, db, "get", "a"); assert rc == 0 and json.loads(out) == [1,2]
    rc,out = cli(WS, db, "get", "nope"); assert rc == 1 and out.strip() == ""
@pytest.mark.req("R12")
def test_R12_del_keys(tmp_path):
    db = str(tmp_path/"x.json")
    for k in ["p1","p2","q"]: cli(WS, db, "set", k, "1")
    assert cli(WS, db, "keys", "p")[1].split() == ["p1","p2"]
    assert cli(WS, db, "del", "q")[0] == 0; assert cli(WS, db, "del", "q")[0] == 1
