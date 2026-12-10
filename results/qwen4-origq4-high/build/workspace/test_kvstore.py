import json
import os

import pytest

from kvstore import KVStore


@pytest.fixture
def store_path(tmp_path):
    return str(tmp_path / "data.json")


class FakeClock:
    """Controllable clock (R7: expiry must use the injected clock)."""

    def __init__(self, start=1000.0):
        self.t = start

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


def test_set_and_get(store_path):
    s = KVStore(store_path)
    s.set("name", "alice")
    assert s.get("name") == "alice"
    assert s.get("missing") is None
    assert s.get("missing", 42) == 42


def test_set_various_json_types(store_path):
    s = KVStore(store_path)
    values = {
        "int": 7,
        "float": 3.5,
        "str": "hello",
        "bool": False,
        "none": None,
        "list": [1, 2, 3],
        "dict": {"nested": {"a": 1}},
    }
    for k, v in values.items():
        s.set(k, v)
    for k, v in values.items():
        assert s.get(k) == v


def test_delete_existing_and_missing(store_path):
    s = KVStore(store_path)
    s.set("k", 1)
    assert s.delete("k") is True
    assert s.get("k") is None
    assert s.delete("k") is False
    assert s.delete("never-existed") is False


def test_keys_sorted_and_prefix(store_path):
    s = KVStore(store_path)
    for k in ["banana", "apple", "app-x", "cherry", "ap"]:
        s.set(k, True)
    assert s.keys() == ["ap", "app-x", "apple", "banana", "cherry"]
    assert s.keys(prefix="app") == ["app-x", "apple"]
    assert s.keys(prefix="zzz") == []
    assert s.keys(prefix="") == s.keys()


def test_persistence_across_instances(store_path):
    s1 = KVStore(store_path)
    s1.set("x", [1, 2])
    s1.set("y", {"a": 1})
    s2 = KVStore(store_path)
    assert s2.get("x") == [1, 2]
    assert s2.get("y") == {"a": 1}
    # deletion persists too
    s2.delete("x")
    s3 = KVStore(store_path)
    assert s3.get("x") is None
    assert s3.get("y") == {"a": 1}


def test_missing_file_is_empty_store(store_path):
    assert not os.path.exists(store_path)
    s = KVStore(store_path)
    assert s.keys() == []
    assert s.get("anything") is None


def test_atomic_write_no_leftover_temp_files(store_path, tmp_path, monkeypatch):
    s = KVStore(store_path)
    replaced = {}
    real_replace = os.replace

    def spy_replace(src, dst):
        replaced["src"] = src
        replaced["dst"] = dst
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy_replace)
    s.set("k", "v")
    assert replaced["dst"] == store_path
    assert os.path.dirname(replaced["src"]) == os.path.dirname(store_path)
    assert os.listdir(tmp_path) == [os.path.basename(store_path)]


def test_file_is_valid_json_with_data(store_path):
    s = KVStore(store_path)
    s.set("k", [1, 2, 3])
    with open(store_path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    assert raw["data"]["k"]["v"] == [1, 2, 3]


def test_clock_is_used(store_path):
    ticks = iter([100.0, 200.0])
    s = KVStore(store_path, clock=lambda: next(ticks))
    s.set("a", 1)
    s.set("b", 2)
    with open(store_path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    assert raw["_ts"] == 200.0


# -- R6/R7/R8: expiry -------------------------------------------------------


def test_ttl_expiry_get(store_path):
    clock = FakeClock()
    s = KVStore(store_path, clock=clock)
    s.set("short", "value", ttl=10)
    s.set("permanent", "value")
    assert s.get("short") == "value"
    clock.advance(10)
    assert s.get("short") is None
    assert s.get("short", "fallback") == "fallback"
    # non-expiring key untouched
    assert s.get("permanent") == "value"


def test_expired_key_hidden_from_keys(store_path):
    clock = FakeClock()
    s = KVStore(store_path, clock=clock)
    s.set("a", 1)
    s.set("b", 2, ttl=5)
    s.set("c", 3, ttl=20)
    clock.advance(5)
    assert s.keys() == ["a", "c"]
    assert s.keys(prefix="b") == []


def test_expired_key_delete_returns_false_and_overwrite_resets_ttl(store_path):
    clock = FakeClock()
    s = KVStore(store_path, clock=clock)
    s.set("k", 1, ttl=5)
    clock.advance(5)
    # expired key behaves as missing for delete
    assert s.delete("k") is False
    # re-setting the key starts a fresh TTL
    s.set("k", 2, ttl=5)
    assert s.get("k") == 2
    clock.advance(4)
    assert s.get("k") == 2
    clock.advance(1)
    assert s.get("k") is None


def test_purge_removes_expired_and_returns_count(store_path):
    clock = FakeClock()
    s = KVStore(store_path, clock=clock)
    s.set("a", 1)
    s.set("b", 2, ttl=5)
    s.set("c", 3, ttl=10)
    clock.advance(10)
    assert s.purge() == 2  # b and c expired, a survives
    assert s.keys() == ["a"]
    # purge with nothing expired is a no-op returning 0
    assert s.purge() == 0


def test_purge_persists_to_disk(store_path):
    clock = FakeClock()
    s = KVStore(store_path, clock=clock)
    s.set("a", 1)
    s.set("b", 2, ttl=5)
    clock.advance(5)
    s.purge()
    # even with the clock rewound, physically purged keys stay gone
    clock.advance(-100)
    s2 = KVStore(store_path)
    assert s2.keys() == ["a"]
    assert s2.get("b") is None


def test_expiry_uses_injected_clock_not_real_time(store_path):
    # A huge TTL means nothing expires on real wall-clock time.
    clock = FakeClock(start=0.0)
    s = KVStore(store_path, clock=clock)
    s.set("k", "v", ttl=3600)
    # Advance the fake clock well past the TTL; real time barely moved.
    clock.advance(10_000)
    assert s.get("k") is None
    assert s.keys() == []


# -- R9-R12: CLI ---------------------------------------------------------------

import subprocess
import sys

from kvstore import main


def run_cli(cwd, *args):
    """Invoke the CLI as a subprocess in *cwd* and return (rc, stdout, stderr)."""
    env = dict(os.environ)
    project_dir = os.path.dirname(os.path.abspath(__file__))
    env["PYTHONPATH"] = project_dir + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "kvstore", *args],
        cwd=cwd, capture_output=True, text=True, env=env,
    )
    return proc.returncode, proc.stdout, proc.stderr


def test_cli_set_then_get(tmp_path):
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "set", "name", '"alice"')
    assert rc == 0
    assert out == ""  # set prints nothing
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "get", "name")
    assert rc == 0
    assert json.loads(out) == "alice"


def test_cli_get_missing_returns_1(tmp_path):
    run_cli(tmp_path, "--db", "db.json", "set", "k", '"v"')
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "get", "nope")
    assert rc == 1
    assert out == ""


def test_cli_get_null_value_returns_0(tmp_path):
    run_cli(tmp_path, "--db", "db.json", "set", "n", "null")
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "get", "n")
    assert rc == 0
    assert out.strip() == "null"


def test_cli_value_json_or_string(tmp_path):
    # valid JSON is parsed
    run_cli(tmp_path, "--db", "db.json", "set", "num", "42")
    run_cli(tmp_path, "--db", "db.json", "set", "arr", "[1, 2]")
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "get", "num")
    assert json.loads(out) == 42
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "get", "arr")
    assert json.loads(out) == [1, 2]
    # invalid JSON stored as string
    rc, _, _ = run_cli(tmp_path, "--db", "db.json", "set", "s", "hello world")
    assert rc == 0
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "get", "s")
    assert json.loads(out) == "hello world"


def test_cli_set_with_ttl(tmp_path):
    # TTL far in the future: key still visible
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "set", "k", '"v"', "--ttl", "99999")
    assert rc == 0
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "get", "k")
    assert rc == 0 and json.loads(out) == "v"


def test_cli_del(tmp_path):
    run_cli(tmp_path, "--db", "db.json", "set", "k", "1")
    rc, _, _ = run_cli(tmp_path, "--db", "db.json", "del", "k")
    assert rc == 0
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "del", "k")
    assert rc == 1
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "del", "never")
    assert rc == 1


def test_cli_keys_with_prefix(tmp_path):
    for k in ["app:a", "app:b", "other"]:
        run_cli(tmp_path, "--db", "db.json", "set", k, "1")
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "keys")
    assert rc == 0
    assert out.splitlines() == ["app:a", "app:b", "other"]
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "keys", "app:")
    assert out.splitlines() == ["app:a", "app:b"]
    rc, out, _ = run_cli(tmp_path, "--db", "db.json", "keys", "zz")
    assert rc == 0 and out == ""


def test_cli_default_db_path(tmp_path):
    rc, out, _ = run_cli(tmp_path, "set", "k", '"v"')
    assert rc == 0
    assert (tmp_path / "kv.json").exists()  # default --db is kv.json
    rc, out, _ = run_cli(tmp_path, "get", "k")
    assert rc == 0 and json.loads(out) == "v"


def test_cli_main_in_process(tmp_path, monkeypatch, capsys):
    db = str(tmp_path / "db.json")
    monkeypatch.chdir(tmp_path)
    assert main(["--db", db, "set", "a", "1"]) == 0
    assert main(["--db", db, "get", "a"]) == 0
    assert capsys.readouterr().out.strip() == "1"
    assert main(["--db", db, "get", "missing"]) == 1
    assert capsys.readouterr().out == ""
    assert main(["--db", db, "del", "a"]) == 0
    assert main(["--db", db, "del", "a"]) == 1
