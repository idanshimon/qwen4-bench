import os
import pytest
from kvstore import KVStore


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "db.json")


def test_set_get(path):
    s = KVStore(path)
    s.set("a", {"x": [1, 2, None]})
    assert s.get("a") == {"x": [1, 2, None]}
    assert s.get("missing") is None
    assert s.get("missing", 5) == 5


def test_delete(path):
    s = KVStore(path)
    s.set("a", 1)
    assert s.delete("a") is True
    assert s.delete("a") is False
    assert s.get("a") is None


def test_keys(path):
    s = KVStore(path)
    for k in ["b", "ab", "aa", "c"]:
        s.set(k, 0)
    assert s.keys() == ["aa", "ab", "b", "c"]
    assert s.keys("a") == ["aa", "ab"]
    assert s.keys("z") == []


def test_persistence(path):
    assert not os.path.exists(path)
    s = KVStore(path)
    assert s.keys() == []
    s.set("k", "v")
    s.set("gone", 1)
    s.delete("gone")
    s2 = KVStore(path)
    assert s2.get("k") == "v"
    assert s2.keys() == ["k"]


def test_atomic_uses_replace_no_temp_left(path, tmp_path, monkeypatch):
    calls = []
    real = os.replace

    def spy(src, dst):
        calls.append((src, dst))
        return real(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    KVStore(path).set("a", 1)
    assert len(calls) == 1
    assert os.path.dirname(calls[0][0]) == str(tmp_path)
    assert os.listdir(tmp_path) == ["db.json"]


def test_failed_write_keeps_old_file(path, tmp_path, monkeypatch):
    s = KVStore(path)
    s.set("a", 1)

    def boom(src, dst):
        raise OSError("fail")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        s.set("b", 2)
    monkeypatch.undo()
    assert KVStore(path).get("b") is None
    assert os.listdir(tmp_path) == ["db.json"]


def test_non_serializable_rejected(path):
    s = KVStore(path)
    with pytest.raises(TypeError):
        s.set("a", object())
    assert s.get("a") is None


class FakeClock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_ttl_expiry(path):
    c = FakeClock()
    s = KVStore(path, clock=c)
    s.set("a", 1, ttl=10)
    s.set("b", 2)
    c.t += 9.9
    assert s.get("a") == 1 and s.keys() == ["a", "b"]
    c.t += 0.1
    assert s.get("a") is None
    assert s.get("a", "d") == "d"
    assert s.keys() == ["b"]
    assert s.delete("a") is False


def test_ttl_reset_by_set(path):
    c = FakeClock()
    s = KVStore(path, clock=c)
    s.set("a", 1, ttl=5)
    s.set("a", 2)
    c.t += 100
    assert s.get("a") == 2


def test_ttl_persists(path):
    c = FakeClock()
    KVStore(path, clock=c).set("a", 1, ttl=10)
    assert KVStore(path, clock=c).get("a") == 1
    c.t += 10
    assert KVStore(path, clock=c).get("a") is None


def test_clock_used_not_time(path, monkeypatch):
    import time
    monkeypatch.setattr(time, "time", lambda: 0)
    c = FakeClock(1e9)
    s = KVStore(path, clock=c)
    s.set("a", 1, ttl=1)
    assert s.get("a") == 1
    c.t += 1
    assert s.get("a") is None


def test_purge(path):
    c = FakeClock()
    s = KVStore(path, clock=c)
    s.set("a", 1, ttl=1)
    s.set("b", 2, ttl=1)
    s.set("c", 3, ttl=100)
    s.set("d", 4)
    assert s.purge() == 0
    c.t += 1
    assert s.purge() == 2
    assert s.purge() == 0
    s2 = KVStore(path, clock=FakeClock(0))  # early clock: purged keys stay gone
    assert s2.keys() == ["c", "d"]


def test_legacy_file_loads(path):
    with open(path, "w") as f:
        f.write('{"x": 1}')
    assert KVStore(path).get("x") == 1


# ---- CLI ----
import json
import subprocess
import sys
from kvstore import main


def cli(path, *args):
    return main(["--db", path, *args])


def test_cli_set_get_json_and_string(path, capsys):
    assert cli(path, "set", "n", "42") == 0
    assert cli(path, "set", "o", '{"a": [1, true]}') == 0
    assert cli(path, "set", "s", "hello world") == 0
    assert capsys.readouterr().out == ""
    assert cli(path, "get", "n") == 0
    assert json.loads(capsys.readouterr().out) == 42
    assert cli(path, "get", "o") == 0
    assert json.loads(capsys.readouterr().out) == {"a": [1, True]}
    assert cli(path, "get", "s") == 0
    assert capsys.readouterr().out == '"hello world"\n'


def test_cli_get_missing(path, capsys):
    assert cli(path, "get", "nope") == 1
    assert capsys.readouterr().out == ""


def test_cli_get_null_value_is_found(path, capsys):
    cli(path, "set", "z", "null")
    assert cli(path, "get", "z") == 0
    assert capsys.readouterr().out == "null\n"


def test_cli_del(path):
    cli(path, "set", "a", "1")
    assert cli(path, "del", "a") == 0
    assert cli(path, "del", "a") == 1


def test_cli_keys(path, capsys):
    for k in ["b", "ab", "aa"]:
        cli(path, "set", k, "1")
    capsys.readouterr()
    assert cli(path, "keys") == 0
    assert capsys.readouterr().out == "aa\nab\nb\n"
    assert cli(path, "keys", "a") == 0
    assert capsys.readouterr().out == "aa\nab\n"


def test_cli_ttl(path, capsys):
    assert cli(path, "set", "t", "1", "--ttl", "-1") == 0  # already expired
    assert cli(path, "get", "t") == 1
    assert cli(path, "set", "u", "1", "--ttl", "1000") == 0
    assert cli(path, "get", "u") == 0


def test_cli_default_db(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["set", "a", "1"]) == 0
    assert (tmp_path / "kv.json").exists()


def test_cli_subprocess(path):
    here = os.path.dirname(os.path.abspath(__file__))
    script = os.path.join(here, "kvstore.py")
    r = subprocess.run([sys.executable, script, "--db", path, "set", "k", "[1]"])
    assert r.returncode == 0
    r = subprocess.run([sys.executable, script, "--db", path, "get", "k"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout == "[1]\n"
    r = subprocess.run([sys.executable, script, "--db", path, "get", "x"])
    assert r.returncode == 1
