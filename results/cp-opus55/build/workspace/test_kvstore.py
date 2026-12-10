import json
import os

import pytest

import kvstore
from kvstore import KVStore


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "store.json")


def test_set_get_various_json_values(path):
    s = KVStore(path)
    values = {"s": "x", "i": 1, "f": 1.5, "b": True, "n": None,
              "l": [1, "a", None], "d": {"nested": {"k": [1, 2]}}}
    for k, v in values.items():
        s.set(k, v)
    for k, v in values.items():
        assert s.get(k) == v


def test_get_default(path):
    s = KVStore(path)
    assert s.get("missing") is None
    assert s.get("missing", 42) == 42
    s.set("none", None)
    assert s.get("none", 42) is None


def test_set_overwrites(path):
    s = KVStore(path)
    s.set("a", 1)
    s.set("a", 2)
    assert s.get("a") == 2


def test_non_serializable_rejected_and_store_unchanged(path):
    s = KVStore(path)
    s.set("a", 1)
    with pytest.raises(TypeError):
        s.set("a", object())
    assert s.get("a") == 1
    assert KVStore(path).get("a") == 1


def test_returned_values_are_isolated(path):
    s = KVStore(path)
    v = [1, 2]
    s.set("a", v)
    v.append(3)
    got = s.get("a")
    got.append(99)
    assert s.get("a") == [1, 2]


def test_delete(path):
    s = KVStore(path)
    s.set("a", 1)
    assert s.delete("a") is True
    assert s.get("a") is None
    assert s.delete("a") is False
    assert s.delete("never") is False


def test_keys_sorted_and_prefix(path):
    s = KVStore(path)
    for k in ["user:2", "user:1", "admin", "user:10", "use"]:
        s.set(k, 0)
    assert s.keys() == ["admin", "use", "user:1", "user:10", "user:2"]
    assert s.keys("user:") == ["user:1", "user:10", "user:2"]
    assert s.keys("zzz") == []
    assert isinstance(s.keys(), list)


def test_missing_file_is_empty_store(path):
    s = KVStore(path)
    assert s.keys() == []
    assert not os.path.exists(path)


def test_persistence_across_instances(path):
    s = KVStore(path)
    s.set("a", {"x": [1, 2]})
    s.set("b", "two")
    s.delete("b")
    s2 = KVStore(path)
    assert s2.get("a") == {"x": [1, 2]}
    assert s2.get("b") is None
    assert s2.keys() == ["a"]
    with open(path) as f:
        assert json.load(f)["data"] == {"a": {"x": [1, 2]}}


def test_legacy_flat_file_is_readable(path):
    with open(path, "w") as f:
        json.dump({"a": 1, "b": [2]}, f)
    s = KVStore(path)
    assert s.keys() == ["a", "b"]
    assert s.get("b") == [2]


def test_atomic_write_uses_temp_in_same_dir_and_replace(path, monkeypatch):
    calls = []
    real_replace = os.replace

    def spy(src, dst):
        calls.append((src, dst))
        return real_replace(src, dst)

    monkeypatch.setattr(kvstore.os, "replace", spy)
    KVStore(path).set("a", 1)
    assert len(calls) == 1
    src, dst = calls[0]
    assert dst == path
    assert os.path.dirname(os.path.abspath(src)) == os.path.dirname(path)
    assert not os.path.exists(src)


def test_failed_write_leaves_old_file_and_no_temp(path, monkeypatch):
    s = KVStore(path)
    s.set("a", 1)

    def boom(src, dst):
        raise OSError("simulated crash")

    monkeypatch.setattr(kvstore.os, "replace", boom)
    with pytest.raises(OSError):
        s.set("a", 2)
    with pytest.raises(OSError):
        s.delete("a")
    assert s.get("a") == 1
    monkeypatch.undo()
    assert KVStore(path).get("a") == 1
    assert os.listdir(os.path.dirname(path)) == ["store.json"]


def test_clock_parameter_accepted(path):
    s = KVStore(path, clock=lambda: 123.0)
    assert s.clock() == 123.0


class FakeClock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += dt


@pytest.fixture
def clock():
    return FakeClock()


def test_ttl_expires_for_get(path, clock):
    s = KVStore(path, clock=clock)
    s.set("a", 1, ttl=10)
    clock.advance(9.999)
    assert s.get("a") == 1
    clock.advance(0.001)  # exactly at expiry -> expired
    assert s.get("a") is None
    assert s.get("a", "dflt") == "dflt"


def test_expired_hidden_from_keys(path, clock):
    s = KVStore(path, clock=clock)
    s.set("p:short", 1, ttl=5)
    s.set("p:long", 2, ttl=50)
    s.set("p:forever", 3)
    clock.advance(10)
    assert s.keys() == ["p:forever", "p:long"]
    assert s.keys("p:s") == []


def test_delete_expired_returns_false(path, clock):
    s = KVStore(path, clock=clock)
    s.set("a", 1, ttl=1)
    clock.advance(2)
    assert s.delete("a") is False
    s.set("b", 1, ttl=10)
    assert s.delete("b") is True
    assert s.delete("b") is False


def test_set_without_ttl_clears_previous_ttl(path, clock):
    s = KVStore(path, clock=clock)
    s.set("a", 1, ttl=1)
    s.set("a", 2)
    clock.advance(100)
    assert s.get("a") == 2


def test_set_revives_expired_key_with_new_ttl(path, clock):
    s = KVStore(path, clock=clock)
    s.set("a", 1, ttl=1)
    clock.advance(5)
    s.set("a", 2, ttl=10)
    clock.advance(5)
    assert s.get("a") == 2


def test_expiry_persists_across_instances(path, clock):
    KVStore(path, clock=clock).set("a", 1, ttl=10)
    s2 = KVStore(path, clock=clock)
    assert s2.get("a") == 1
    clock.advance(10)
    assert s2.get("a") is None
    assert KVStore(path, clock=clock).keys() == []


def test_uses_injected_clock_not_time_time(path, clock, monkeypatch):
    def forbidden():
        raise AssertionError("time.time must not be called")

    monkeypatch.setattr(kvstore.time, "time", forbidden)
    s = KVStore(path, clock=clock)
    s.set("a", 1, ttl=5)
    s.get("a"); s.keys(); s.purge(); s.delete("a")


@pytest.mark.parametrize("bad, exc", [(0, ValueError), (-1, ValueError),
                                      (float("nan"), ValueError),
                                      ("5", TypeError), (True, TypeError)])
def test_invalid_ttl_rejected(path, clock, bad, exc):
    s = KVStore(path, clock=clock)
    s.set("a", 1)
    with pytest.raises(exc):
        s.set("a", 2, ttl=bad)
    assert s.get("a") == 1


def test_purge_removes_expired_and_persists(path, clock):
    s = KVStore(path, clock=clock)
    s.set("x", 1, ttl=1)
    s.set("y", 2, ttl=2)
    s.set("z", 3, ttl=100)
    s.set("w", 4)
    assert s.purge() == 0
    clock.advance(5)
    assert s.purge() == 2
    assert s.purge() == 0
    with open(path) as f:
        raw = json.load(f)
    assert sorted(raw["data"]) == ["w", "z"]
    assert sorted(raw["expires"]) == ["z"]
    # Even with time rewound, purged keys are gone for good.
    clock.t = 0
    assert KVStore(path, clock=clock).keys() == ["w", "z"]


def test_purge_failure_rolls_back(path, clock, monkeypatch):
    s = KVStore(path, clock=clock)
    s.set("x", 1, ttl=1)
    clock.advance(5)
    monkeypatch.setattr(kvstore.os, "replace", lambda a, b: (_ for _ in ()).throw(OSError()))
    with pytest.raises(OSError):
        s.purge()
    monkeypatch.undo()
    assert s.purge() == 1


# ---- CLI ----

@pytest.fixture
def cli(path, capsys):
    def run(*args):
        code = kvstore.main(["--db", path, *args])
        return code, capsys.readouterr().out
    return run


def test_cli_set_get_json_and_string(cli):
    assert cli("set", "n", "42") == (0, "")
    assert cli("set", "obj", '{"a": [1, true, null]}') == (0, "")
    assert cli("set", "s", "hello world") == (0, "")
    assert cli("set", "q", '"quoted"') == (0, "")
    assert cli("get", "n") == (0, "42\n")
    assert cli("get", "obj") == (0, '{"a": [1, true, null]}\n')
    assert cli("get", "s") == (0, '"hello world"\n')
    assert cli("get", "q") == (0, '"quoted"\n')


def test_cli_get_missing(cli):
    assert cli("get", "nope") == (1, "")


def test_cli_get_stored_null_is_found(cli):
    cli("set", "z", "null")
    assert cli("get", "z") == (0, "null\n")


def test_cli_del(cli):
    cli("set", "a", "1")
    assert cli("del", "a") == (0, "")
    assert cli("del", "a") == (1, "")
    assert cli("get", "a") == (1, "")


def test_cli_keys(cli):
    for k in ["b:2", "a", "b:1"]:
        cli("set", k, "0")
    assert cli("keys") == (0, "a\nb:1\nb:2\n")
    assert cli("keys", "b:") == (0, "b:1\nb:2\n")
    assert cli("keys", "zz") == (0, "")


def test_cli_ttl(cli, clock, monkeypatch):
    import functools
    monkeypatch.setattr(kvstore, "KVStore", functools.partial(KVStore, clock=clock))
    assert cli("set", "a", "1", "--ttl", "5") == (0, "")
    assert cli("set", "b", "2") == (0, "")
    assert cli("get", "a") == (0, "1\n")
    clock.advance(5)
    assert cli("get", "a") == (1, "")
    assert cli("keys") == (0, "b\n")
    assert cli("del", "a") == (1, "")


def test_cli_invalid_ttl_and_usage_errors(cli):
    with pytest.raises(SystemExit) as e:
        cli("set", "a", "1", "--ttl", "-1")
    assert e.value.code == 2
    with pytest.raises(SystemExit) as e:
        cli("set", "a", "1", "--ttl", "abc")
    assert e.value.code == 2
    with pytest.raises(SystemExit):
        cli("bogus")
    with pytest.raises(SystemExit):
        cli()
    assert cli("get", "a") == (1, "")


def test_cli_default_db(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert kvstore.main(["set", "a", "1"]) == 0
    assert KVStore(str(tmp_path / "kv.json")).get("a") == 1


def test_cli_as_script(tmp_path):
    import subprocess
    import sys
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kvstore.py")
    db = str(tmp_path / "db.json")

    def run(*a):
        return subprocess.run([sys.executable, script, "--db", db, *a],
                              capture_output=True, text=True)

    assert run("set", "k", "[1,2]").returncode == 0
    r = run("get", "k")
    assert (r.returncode, r.stdout) == (0, "[1, 2]\n")
    assert run("get", "missing").returncode == 1
    assert run("del", "k").returncode == 0
    assert run("del", "k").returncode == 1
