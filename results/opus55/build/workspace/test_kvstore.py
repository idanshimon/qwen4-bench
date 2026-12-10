import os
from unittest import mock

import pytest

from kvstore import KVStore


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "store.json")


def test_set_get(path):
    s = KVStore(path)
    s.set("a", {"x": [1, 2.5, None, True, "s"]})
    assert s.get("a") == {"x": [1, 2.5, None, True, "s"]}
    assert s.get("missing") is None
    assert s.get("missing", 7) == 7


def test_non_serializable_rejected(path):
    s = KVStore(path)
    with pytest.raises(TypeError):
        s.set("a", object())
    assert s.get("a") is None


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
    assert KVStore(path).keys() == []
    s = KVStore(path)
    s.set("a", [1, 2])
    s.set("b", 2)
    s.delete("b")
    s2 = KVStore(path)
    assert s2.get("a") == [1, 2]
    assert s2.keys() == ["a"]


def test_atomic_write_uses_replace_in_same_dir(path):
    s = KVStore(path)
    real = os.replace
    calls = []

    def spy(src, dst):
        calls.append((src, dst))
        return real(src, dst)

    with mock.patch("kvstore.os.replace", side_effect=spy):
        s.set("a", 1)
    assert len(calls) == 1
    src, dst = calls[0]
    assert dst == path
    assert os.path.dirname(os.path.abspath(src)) == os.path.dirname(path)


def test_failed_write_keeps_old_file(path, tmp_path):
    s = KVStore(path)
    s.set("a", 1)
    with mock.patch("kvstore.os.replace", side_effect=OSError("boom")):
        with pytest.raises(OSError):
            s.set("a", 2)
    assert KVStore(path).get("a") == 1
    assert os.listdir(tmp_path) == ["store.json"]  # temp file cleaned up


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
    assert s.get("b") == 2


def test_set_without_ttl_clears_expiry(path):
    c = FakeClock()
    s = KVStore(path, clock=c)
    s.set("a", 1, ttl=5)
    s.set("a", 2)
    c.t += 100
    assert s.get("a") == 2


def test_delete_live_ttl_key(path):
    c = FakeClock()
    s = KVStore(path, clock=c)
    s.set("a", 1, ttl=5)
    assert s.delete("a") is True


def test_never_uses_time_time(path):
    c = FakeClock()
    with mock.patch("time.time", side_effect=AssertionError("time.time used")):
        s = KVStore(path, clock=c)
        s.set("a", 1, ttl=5)
        s.get("a"); s.keys(); s.purge(); s.delete("a")


def test_expiry_persists(path):
    c = FakeClock()
    KVStore(path, clock=c).set("a", 1, ttl=5)
    assert KVStore(path, clock=c).get("a") == 1
    c.t += 5
    assert KVStore(path, clock=c).get("a") is None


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
    assert s._data.keys() == {"c", "d"}
    s2 = KVStore(path, clock=c)
    assert set(s2._data) == {"c", "d"}
    assert s2.keys() == ["c", "d"]


def test_legacy_file_loads(path):
    import json
    with open(path, "w") as f:
        json.dump({"a": 1}, f)
    assert KVStore(path).get("a") == 1


# ---- CLI ----
import json
import subprocess
import sys

from kvstore import main


def run(db, *args):
    return main(["--db", db, *args])


def test_cli_set_get_json_and_string(path, capsys):
    assert run(path, "set", "n", "42") == 0
    assert run(path, "set", "o", '{"a": [1, null]}') == 0
    assert run(path, "set", "s", "hello world") == 0
    assert run(path, "set", "z", "null") == 0
    assert capsys.readouterr().out == ""
    assert KVStore(path).get("n") == 42
    for key, expected in [("n", 42), ("o", {"a": [1, None]}),
                          ("s", "hello world"), ("z", None)]:
        assert run(path, "get", key) == 0
        assert json.loads(capsys.readouterr().out) == expected


def test_cli_get_missing(path, capsys):
    assert run(path, "get", "nope") == 1
    assert capsys.readouterr().out == ""


def test_cli_del(path):
    run(path, "set", "a", "1")
    assert run(path, "del", "a") == 0
    assert run(path, "del", "a") == 1


def test_cli_keys(path, capsys):
    for k in ["b", "ab", "aa"]:
        run(path, "set", k, "1")
    capsys.readouterr()
    assert run(path, "keys") == 0
    assert capsys.readouterr().out == "aa\nab\nb\n"
    assert run(path, "keys", "a") == 0
    assert capsys.readouterr().out == "aa\nab\n"
    assert run(path, "keys", "q") == 0
    assert capsys.readouterr().out == ""


def test_cli_ttl(path, capsys):
    with mock.patch("time.time", return_value=1000.0):
        assert run(path, "set", "a", "1", "--ttl", "5") == 0
    with mock.patch("time.time", return_value=1004.0):
        assert run(path, "get", "a") == 0
    with mock.patch("time.time", return_value=1005.0):
        assert run(path, "get", "a") == 1


def test_cli_default_db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["set", "a", "1"]) == 0
    assert KVStore(str(tmp_path / "kv.json")).get("a") == 1


def test_cli_subprocess(path):
    script = os.path.join(os.path.dirname(__file__), "kvstore.py")
    r = subprocess.run([sys.executable, script, "--db", path, "set", "k", "[1]"])
    assert r.returncode == 0
    r = subprocess.run([sys.executable, script, "--db", path, "get", "k"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and json.loads(r.stdout) == [1]
    r = subprocess.run([sys.executable, script, "--db", path, "get", "x"])
    assert r.returncode == 1
