import json
import os
import time

import pytest

from kvstore import KVStore, main


@pytest.fixture
def store(tmp_path):
    return KVStore(str(tmp_path / "store.json"))


def test_set_and_get(store):
    store.set("a", 1)
    store.set("b", {"nested": [1, 2, 3]})
    assert store.get("a") == 1
    assert store.get("b") == {"nested": [1, 2, 3]}


def test_get_default(store):
    assert store.get("missing") is None
    assert store.get("missing", 42) == 42
    store.set("missing", None)
    assert store.get("missing") is None
    assert store.get("missing", 42) is None


def test_delete_existing_and_missing(store):
    store.set("a", 1)
    assert store.delete("a") is True
    assert store.get("a") is None
    assert store.delete("a") is False
    assert store.delete("never-set") is False


def test_keys_sorted_and_prefixed(store):
    store.set("banana", 1)
    store.set("apple", 2)
    store.set("cherry", 3)
    store.set("apricot", 4)
    assert store.keys() == ["apple", "apricot", "banana", "cherry"]
    assert store.keys("ap") == ["apple", "apricot"]
    assert store.keys("zz") == []


def test_persistence_across_instances(store, tmp_path):
    store.set("a", [1, 2])
    other = KVStore(str(tmp_path / "store.json"))
    assert other.get("a") == [1, 2]


def test_missing_file_is_empty_store(tmp_path):
    path = str(tmp_path / "nope.json")
    store = KVStore(path)
    assert store.keys() == []
    assert store.get("x") is None
    store.set("x", True)
    assert KVStore(path).get("x") is True


def test_write_is_atomic(tmp_path, monkeypatch):
    path = tmp_path / "store.json"
    store = KVStore(str(path))
    store.set("a", 1)
    original = path.read_bytes()

    calls = {"n": 0}
    real_replace = os.replace

    def failing_replace(src, dst):
        calls["n"] += 1
        raise OSError("boom")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError):
        store.set("b", 2)
    monkeypatch.undo()

    # Original file untouched after the failed write.
    assert path.read_bytes() == original
    assert KVStore(str(path)).get("a") == 1
    # No leftover temp files in the directory.
    assert [p.name for p in tmp_path.iterdir()] == ["store.json"]
    assert calls["n"] == 1


def test_delete_persists(store, tmp_path):
    store.set("a", 1)
    store.set("b", 2)
    store.delete("a")
    assert KVStore(str(tmp_path / "store.json")).keys() == ["b"]


class FakeClock:
    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def timed(tmp_path):
    clock = FakeClock()
    return KVStore(str(tmp_path / "store.json"), clock=clock), clock


def test_ttl_set_and_get(timed):
    store, clock = timed
    store.set("a", 1)
    store.set("b", 2, ttl=10)
    clock.advance(5)
    assert store.get("a") == 1
    assert store.get("b") == 2
    clock.advance(5)  # exactly at expiry boundary
    assert store.get("b") is None
    assert store.get("b", "gone") == "gone"
    assert store.get("a") == 1


def test_expired_keys_hidden_from_keys_and_delete(timed):
    store, clock = timed
    store.set("a", 1, ttl=5)
    store.set("b", 2)
    clock.advance(5)
    assert store.keys() == ["b"]
    assert store.keys("a") == []
    assert store.delete("a") is False
    assert store.delete("b") is True


def test_expired_key_can_be_overwritten(timed):
    store, clock = timed
    store.set("a", 1, ttl=5)
    clock.advance(6)
    store.set("a", 9, ttl=10)
    assert store.get("a") == 9
    clock.advance(10)
    assert store.get("a") is None


def test_ttl_uses_injected_clock_only(tmp_path):
    clock = FakeClock(1000.0)
    path = str(tmp_path / "store.json")
    store = KVStore(path, clock=clock)
    store.set("a", 1, ttl=10)
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    assert payload["data"]["a"] == {"v": 1, "e": 1010.0}


def test_purge_removes_expired_and_persists(timed, tmp_path):
    store, clock = timed
    store.set("a", 1, ttl=5)
    store.set("b", 2, ttl=20)
    store.set("c", 3)
    clock.advance(10)
    assert store.purge() == 1
    assert store.purge() == 0

    other = KVStore(str(tmp_path / "store.json"), clock=clock)
    assert other.keys() == ["b", "c"]
    assert other.get("a") is None


def test_purge_returns_zero_when_nothing_expired(timed):
    store, _ = timed
    store.set("a", 1)
    store.set("b", 2, ttl=100)
    assert store.purge() == 0


def test_cli_set_json_and_string_values(tmp_path, capsys):
    db = str(tmp_path / "kv.json")
    assert main(["--db", db, "set", "a", "42"]) == 0
    assert main(["--db", db, "set", "b", "hello"]) == 0
    assert main(["--db", db, "set", "c", '{"x": 1}']) == 0
    assert capsys.readouterr().out == ""
    assert KVStore(db).get("a") == 42
    assert KVStore(db).get("b") == "hello"
    assert KVStore(db).get("c") == {"x": 1}


def test_cli_set_with_ttl(tmp_path):
    db = str(tmp_path / "kv.json")
    before = time.time()
    assert main(["--db", db, "set", "a", "1", "--ttl", "5"]) == 0
    with open(db, encoding="utf-8") as f:
        payload = json.load(f)
    after = time.time()
    assert before + 5 <= payload["data"]["a"]["e"] <= after + 5


def test_cli_get(tmp_path, capsys):
    db = str(tmp_path / "kv.json")
    main(["--db", db, "set", "a", "42"])
    assert main(["--db", db, "get", "a"]) == 0
    assert capsys.readouterr().out == "42\n"
    main(["--db", db, "set", "s", "text"])
    assert main(["--db", db, "get", "s"]) == 0
    assert capsys.readouterr().out == '"text"\n'


def test_cli_get_missing(tmp_path, capsys):
    db = str(tmp_path / "kv.json")
    assert main(["--db", db, "get", "nope"]) == 1
    assert capsys.readouterr().out == ""


def test_cli_del(tmp_path):
    db = str(tmp_path / "kv.json")
    main(["--db", db, "set", "a", "1"])
    assert main(["--db", db, "del", "a"]) == 0
    assert main(["--db", db, "del", "a"]) == 1


def test_cli_keys(tmp_path, capsys):
    db = str(tmp_path / "kv.json")
    for k in ("banana", "apple", "apricot"):
        main(["--db", db, "set", k, "1"])
    assert main(["--db", db, "keys"]) == 0
    assert capsys.readouterr().out == "apple\napricot\nbanana\n"
    assert main(["--db", db, "keys", "ap"]) == 0
    assert capsys.readouterr().out == "apple\napricot\n"
    assert main(["--db", db, "keys", "zz"]) == 0
    assert capsys.readouterr().out == ""


def test_cli_default_db(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["set", "a", "1"]) == 0
    assert (tmp_path / "kv.json").exists()
    assert main(["get", "a"]) == 0
    assert capsys.readouterr().out == "1\n"


def test_clock_used_for_metadata(tmp_path):
    ticks = iter([100.0, 200.0])
    path = str(tmp_path / "store.json")
    store = KVStore(path, clock=lambda: next(ticks))
    store.set("a", 1)
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    assert payload["updated_at"] == 100.0