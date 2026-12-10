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
    values = {
        "s": "hello",
        "i": 42,
        "f": 3.5,
        "b": True,
        "n": None,
        "l": [1, "two", [3]],
        "d": {"a": {"b": [1, 2]}},
    }
    for k, v in values.items():
        s.set(k, v)
    for k, v in values.items():
        assert s.get(k) == v


def test_get_default(path):
    s = KVStore(path)
    assert s.get("missing") is None
    assert s.get("missing", 7) == 7
    s.set("none", None)
    assert s.get("none", 7) is None


def test_overwrite(path):
    s = KVStore(path)
    s.set("k", 1)
    s.set("k", 2)
    assert s.get("k") == 2


def test_non_serializable_value_rejected_without_change(path):
    s = KVStore(path)
    s.set("k", 1)
    with pytest.raises(TypeError):
        s.set("k", object())
    assert s.get("k") == 1
    assert KVStore(path).get("k") == 1


def test_stored_values_isolated_from_caller_mutation(path):
    s = KVStore(path)
    v = {"a": [1]}
    s.set("k", v)
    v["a"].append(2)
    assert s.get("k") == {"a": [1]}
    s.get("k")["a"].append(3)
    assert s.get("k") == {"a": [1]}


def test_delete(path):
    s = KVStore(path)
    s.set("k", 1)
    assert s.delete("k") is True
    assert s.get("k") is None
    assert s.delete("k") is False
    assert s.delete("never") is False
    assert KVStore(path).get("k") is None


def test_keys_sorted_and_prefix(path):
    s = KVStore(path)
    for k in ["b", "a:2", "a:1", "c", "ab"]:
        s.set(k, 0)
    assert s.keys() == ["a:1", "a:2", "ab", "b", "c"]
    assert s.keys("a") == ["a:1", "a:2", "ab"]
    assert s.keys("a:") == ["a:1", "a:2"]
    assert s.keys("zzz") == []


def test_missing_file_is_empty(path):
    s = KVStore(path)
    assert s.keys() == []
    assert not os.path.exists(path)


def test_persistence_across_instances(path):
    s = KVStore(path)
    s.set("x", {"y": [1, 2]})
    s.set("z", "gone")
    s.delete("z")
    s2 = KVStore(path)
    assert s2.get("x") == {"y": [1, 2]}
    assert s2.keys() == ["x"]


def test_loads_legacy_flat_file(path):
    with open(path, "w") as f:
        json.dump({"a": 1, "b": {"c": 2}}, f)
    s = KVStore(path)
    assert s.keys() == ["a", "b"]
    assert s.get("b") == {"c": 2}
    s.set("d", 3, ttl=10)
    assert KVStore(path).keys() == ["a", "b", "d"]


def test_accepts_pathlike_and_clock(tmp_path):
    s = KVStore(tmp_path / "p.json", clock=lambda: 0.0)
    s.set("k", 1)
    assert KVStore(tmp_path / "p.json").get("k") == 1


def test_atomic_write_uses_temp_in_same_dir_and_replace(path, monkeypatch):
    calls = []
    real_replace = os.replace

    def spy(src, dst):
        calls.append((src, dst))
        assert os.path.dirname(os.path.abspath(src)) == os.path.dirname(
            os.path.abspath(dst)
        )
        real_replace(src, dst)

    monkeypatch.setattr(kvstore.os, "replace", spy)
    s = KVStore(path)
    s.set("k", 1)
    s.delete("k")
    assert len(calls) == 2
    assert all(dst == path for _, dst in calls)
    assert sorted(os.listdir(os.path.dirname(path))) == ["store.json"]


def test_failed_write_leaves_file_intact_and_no_temp(path, monkeypatch):
    s = KVStore(path)
    s.set("k", "original")

    def boom(src, dst):
        raise OSError("simulated crash")

    monkeypatch.setattr(kvstore.os, "replace", boom)
    with pytest.raises(OSError):
        s.set("k", "new")
    with pytest.raises(OSError):
        s.delete("k")
    monkeypatch.undo()

    assert s.get("k") == "original"
    assert KVStore(path).get("k") == "original"
    assert os.listdir(os.path.dirname(path)) == ["store.json"]


class FakeClock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


def test_ttl_expires_for_get(path, clock):
    s = KVStore(path, clock=clock)
    s.set("k", "v", ttl=10)
    clock.advance(9.999)
    assert s.get("k") == "v"
    clock.advance(0.001)  # exactly at expiry time -> expired
    assert s.get("k") is None
    assert s.get("k", "dflt") == "dflt"


def test_no_ttl_never_expires(path, clock):
    s = KVStore(path, clock=clock)
    s.set("k", "v")
    clock.advance(10**9)
    assert s.get("k") == "v"


def test_expired_keys_hidden_from_keys(path, clock):
    s = KVStore(path, clock=clock)
    s.set("a:short", 1, ttl=5)
    s.set("a:long", 2, ttl=50)
    s.set("a:forever", 3)
    assert s.keys("a:") == ["a:forever", "a:long", "a:short"]
    clock.advance(5)
    assert s.keys("a:") == ["a:forever", "a:long"]
    clock.advance(45)
    assert s.keys() == ["a:forever"]


def test_delete_expired_returns_false(path, clock):
    s = KVStore(path, clock=clock)
    s.set("k", 1, ttl=1)
    clock.advance(1)
    assert s.delete("k") is False
    s.set("live", 1, ttl=100)
    assert s.delete("live") is True
    assert s.get("live") is None


def test_set_overwrite_resets_or_clears_ttl(path, clock):
    s = KVStore(path, clock=clock)
    s.set("k", 1, ttl=5)
    clock.advance(4)
    s.set("k", 2, ttl=5)  # new ttl counted from now
    clock.advance(4)
    assert s.get("k") == 2
    s.set("k", 3)  # no ttl -> persistent
    clock.advance(1000)
    assert s.get("k") == 3


def test_set_revives_expired_key(path, clock):
    s = KVStore(path, clock=clock)
    s.set("k", 1, ttl=1)
    clock.advance(2)
    s.set("k", 2)
    assert s.get("k") == 2


def test_expiry_persists_across_instances(path, clock):
    KVStore(path, clock=clock).set("k", "v", ttl=10)
    clock.advance(5)
    assert KVStore(path, clock=clock).get("k") == "v"
    clock.advance(5)
    assert KVStore(path, clock=clock).get("k") is None


def test_expiry_uses_injected_clock_not_time(path, clock, monkeypatch):
    def forbidden():
        raise AssertionError("time.time must not be called")

    monkeypatch.setattr(kvstore.time, "time", forbidden)
    s = KVStore(path, clock=clock)
    s.set("k", 1, ttl=10)
    s.get("k")
    s.keys()
    s.purge()
    s.delete("k")


def test_invalid_ttl_rejected(path, clock):
    s = KVStore(path, clock=clock)
    for bad in (0, -1, float("inf"), float("nan")):
        with pytest.raises(ValueError):
            s.set("k", 1, ttl=bad)
    for bad in ("10", True):
        with pytest.raises(TypeError):
            s.set("k", 1, ttl=bad)
    assert s.keys() == []
    s.set("k", 1, ttl=0.5)
    assert s.get("k") == 1


def test_purge_removes_expired_and_persists(path, clock):
    s = KVStore(path, clock=clock)
    s.set("a", 1, ttl=1)
    s.set("b", 2, ttl=2)
    s.set("c", 3, ttl=100)
    s.set("d", 4)
    clock.advance(2)
    assert s.purge() == 2
    assert s.keys() == ["c", "d"]
    with open(path) as f:
        raw = f.read()
    assert '"a"' not in raw and '"b"' not in raw
    reopened = KVStore(path, clock=clock)
    assert reopened.keys() == ["c", "d"]
    assert reopened.purge() == 0
    clock.advance(98)
    assert reopened.purge() == 1
    assert KVStore(path, clock=clock).keys() == ["d"]


def test_purge_with_nothing_expired_does_not_write(path, clock, monkeypatch):
    s = KVStore(path, clock=clock)
    assert s.purge() == 0
    assert not os.path.exists(path)
    s.set("k", 1, ttl=10)

    def boom(src, dst):
        raise AssertionError("unexpected write")

    monkeypatch.setattr(kvstore.os, "replace", boom)
    assert s.purge() == 0


def test_failed_purge_leaves_state_intact(path, clock, monkeypatch):
    s = KVStore(path, clock=clock)
    s.set("k", 1, ttl=1)
    clock.advance(1)

    def boom(src, dst):
        raise OSError("simulated crash")

    monkeypatch.setattr(kvstore.os, "replace", boom)
    with pytest.raises(OSError):
        s.purge()
    monkeypatch.undo()
    assert s.purge() == 1


# ---------------------------------------------------------------- CLI


@pytest.fixture
def cli(tmp_path, capsys):
    db = str(tmp_path / "cli.json")

    def run(*args):
        code = kvstore.main(["--db", db, *args])
        out, err = capsys.readouterr()
        return code, out, err

    run.db = db
    return run


def test_cli_set_get_roundtrip_json_values(cli):
    cases = [
        ("42", 42),
        ("3.5", 3.5),
        ("true", True),
        ("null", None),
        ('"quoted"', "quoted"),
        ("[1, 2]", [1, 2]),
        ('{"a": {"b": 1}}', {"a": {"b": 1}}),
        ("-5", -5),
    ]
    for i, (text, expected) in enumerate(cases):
        assert cli("set", f"k{i}", text) == (0, "", "")
        assert KVStore(cli.db).get(f"k{i}") == expected
        code, out, _ = cli("get", f"k{i}")
        assert code == 0
        assert json.loads(out) == expected
        assert out.endswith("\n") and out.count("\n") == 1


def test_cli_invalid_json_stored_as_string(cli):
    for text in ["hello world", "{not json", "", "NaN", "Infinity"]:
        assert cli("set", "k", text)[0] == 0
        assert KVStore(cli.db).get("k") == text
        assert cli("get", "k")[1] == json.dumps(text) + "\n"


def test_cli_get_non_ascii(cli):
    cli("set", "k", "héllo")
    assert cli("get", "k") == (0, '"héllo"\n', "")


def test_cli_get_missing(cli):
    assert cli("get", "nope") == (1, "", "")


def test_cli_get_stored_null_is_found(cli):
    cli("set", "k", "null")
    assert cli("get", "k") == (0, "null\n", "")


def test_cli_del(cli):
    cli("set", "k", "1")
    assert cli("del", "k") == (0, "", "")
    assert cli("del", "k") == (1, "", "")
    assert cli("get", "k")[0] == 1


def test_cli_keys(cli):
    assert cli("keys") == (0, "", "")
    for k in ["b", "a:2", "a:1"]:
        cli("set", k, "0")
    assert cli("keys") == (0, "a:1\na:2\nb\n", "")
    assert cli("keys", "a:") == (0, "a:1\na:2\n", "")
    assert cli("keys", "zzz") == (0, "", "")


def test_cli_ttl(cli, clock, monkeypatch):
    real = kvstore.KVStore
    monkeypatch.setattr(kvstore, "KVStore", lambda path: real(path, clock=clock))
    assert cli("set", "k", "1", "--ttl", "10") == (0, "", "")
    assert cli("set", "p", "2") == (0, "", "")
    clock.advance(9)
    assert cli("get", "k") == (0, "1\n", "")
    clock.advance(1)
    assert cli("get", "k") == (1, "", "")
    assert cli("keys") == (0, "p\n", "")
    assert cli("del", "k")[0] == 1


def test_cli_invalid_ttl(cli):
    code, out, err = cli("set", "k", "1", "--ttl", "-1")
    assert code == 2 and out == "" and "ttl" in err
    code, _, err = cli("set", "k", "1", "--ttl", "abc")
    assert code == 2 and "invalid float" in err
    assert not os.path.exists(cli.db)


def test_cli_default_db(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert kvstore.main(["set", "k", "1"]) == 0
    assert KVStore(tmp_path / "kv.json").get("k") == 1
    assert kvstore.main(["get", "k"]) == 0
    assert capsys.readouterr().out == "1\n"


def test_cli_usage_errors_return_2(cli):
    assert cli()[0] == 2
    assert cli("bogus")[0] == 2
    assert cli("get")[0] == 2


def test_cli_corrupt_db_reports_error(cli):
    with open(cli.db, "w") as f:
        f.write("{broken")
    code, out, err = cli("get", "k")
    assert code == 2 and out == "" and err.startswith("kvstore: error:")


def test_cli_as_script(tmp_path):
    import subprocess
    import sys

    script = os.path.join(os.path.dirname(os.path.abspath(kvstore.__file__)), "kvstore.py")
    db = str(tmp_path / "s.json")

    def run(*args):
        return subprocess.run(
            [sys.executable, script, "--db", db, *args], capture_output=True, text=True
        )

    r = run("set", "k", '{"x": 1}')
    assert (r.returncode, r.stdout) == (0, "")
    r = run("get", "k")
    assert (r.returncode, json.loads(r.stdout)) == (0, {"x": 1})
    assert run("get", "missing").returncode == 1
    assert run("del", "k").returncode == 0
    assert run("del", "k").returncode == 1
