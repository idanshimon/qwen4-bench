import json
from pathlib import Path
import subprocess
import sys

import pytest

import kvstore
from kvstore import KVStore


def test_missing_file_and_defaults(tmp_path):
    store = KVStore(tmp_path / "store.json", clock=lambda: 123.0)
    fallback = object()

    assert store.keys() == []
    assert store.get("missing") is None
    assert store.get("missing", fallback) is fallback
    assert store.delete("missing") is False


@pytest.mark.parametrize("value", [None, False, 42, 1.5, "café", [1, None], {"a": [True]}])
def test_set_get_and_persistence(tmp_path, value):
    path = tmp_path / "store.json"
    store = KVStore(path)
    store.set("key", "old")
    store.set("key", value)

    assert store.get("key", "fallback") == value
    assert json.loads(path.read_text(encoding="utf-8")) == {"key": value}
    assert KVStore(str(path)).get("key", "fallback") == value


def test_delete_persists_without_removing_other_keys(tmp_path):
    path = tmp_path / "store.json"
    store = KVStore(path)
    store.set("remove", None)
    store.set("keep", 0)

    assert store.delete("remove") is True
    assert store.delete("remove") is False
    assert store.get("remove", "missing") == "missing"
    assert KVStore(path).keys() == ["keep"]
    assert KVStore(path).get("keep") == 0


def test_keys_sorted_and_filtered(tmp_path):
    store = KVStore(tmp_path / "store.json")
    for key in ("app:z", "banana", "app:aa", "app:a", "apple", ""):
        store.set(key, 0)

    assert store.keys() == ["", "app:a", "app:aa", "app:z", "apple", "banana"]
    assert store.keys("app:") == ["app:a", "app:aa", "app:z"]
    assert store.keys("missing") == []


def test_writes_replace_from_a_complete_temp_file(tmp_path, monkeypatch):
    path = tmp_path / "store.json"
    store = KVStore(path)
    store.set("key", "old")
    real_replace = kvstore.os.replace
    written = []

    def check_replace(source, destination):
        source, destination = Path(source), Path(destination)
        assert source != destination
        assert source.parent == destination.parent == tmp_path
        assert destination == path
        written.append(
            (json.loads(destination.read_text()), json.loads(source.read_text()))
        )
        real_replace(source, destination)

    monkeypatch.setattr(kvstore.os, "replace", check_replace)
    store.set("key", "new")
    store.delete("key")

    assert written == [({"key": "old"}, {"key": "new"}), ({"key": "new"}, {})]
    assert list(tmp_path.iterdir()) == [path]


def test_failed_replace_leaves_existing_data_intact(tmp_path, monkeypatch):
    path = tmp_path / "store.json"
    store = KVStore(path)
    store.set("key", "old")

    def fail_replace(source, destination):
        raise OSError("replace failed")

    monkeypatch.setattr(kvstore.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        store.set("key", "new")

    assert store.get("key") == "old"
    assert KVStore(path).get("key") == "old"
    assert list(tmp_path.iterdir()) == [path]


class FakeClock:
    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


def test_expiry_at_deadline_hides_keys_and_persists_across_reopen(tmp_path):
    path = tmp_path / "store.json"
    clock = FakeClock()
    store = KVStore(path, clock=clock)
    store.set("app:z", "permanent")
    store.set("app:a", None, ttl=2.5)
    store.set("other", False)

    clock.now = 102.0
    reopened = KVStore(path, clock=clock)
    assert reopened.get("app:a", "missing") is None
    assert reopened.keys("app:") == ["app:a", "app:z"]
    before_expiry = path.read_bytes()

    clock.now = 102.5
    assert reopened.get("app:a", "missing") == "missing"
    assert reopened.keys() == ["app:z", "other"]
    assert reopened.keys("app:") == ["app:z"]
    assert reopened.delete("app:a") is False
    assert path.read_bytes() == before_expiry
    assert KVStore(path, clock=clock).get("app:a", "missing") == "missing"


@pytest.mark.parametrize("ttl", [0, -1])
def test_nonpositive_ttl_expires_immediately(tmp_path, ttl):
    store = KVStore(tmp_path / "store.json", clock=FakeClock())
    store.set("key", "value", ttl=ttl)

    assert store.get("key") is None
    assert store.keys() == []
    assert store.delete("key") is False
    assert store.purge() == 1


def test_overwriting_resets_or_clears_expiry(tmp_path):
    path = tmp_path / "store.json"
    clock = FakeClock()
    store = KVStore(path, clock=clock)
    store.set("refresh", "old", ttl=2)
    store.set("clear", "old", ttl=2)

    clock.now = 101.0
    store.set("refresh", "refreshed", ttl=5)
    store.set("clear", "permanent")

    clock.now = 105.0
    reopened = KVStore(path, clock=clock)
    assert reopened.get("refresh") == "refreshed"
    assert reopened.get("clear") == "permanent"
    clock.now = 106.0
    assert reopened.get("refresh") is None
    assert reopened.get("clear") == "permanent"


def test_delete_live_ttl_key_does_not_leave_expiry_metadata(tmp_path):
    path = tmp_path / "store.json"
    clock = FakeClock()
    store = KVStore(path, clock=clock)
    store.set("key", "value", ttl=5)
    assert store.delete("key") is True

    clock.now += 5
    reopened = KVStore(path, clock=clock)
    assert reopened.keys() == []
    assert reopened.purge() == 0


def test_purge_removes_only_expired_entries_from_disk(tmp_path):
    path = tmp_path / "store.json"
    clock = FakeClock()
    store = KVStore(path, clock=clock)
    store.set("expired-one", 1, ttl=1)
    store.set("expired-two", 2, ttl=2)
    store.set("live", 3, ttl=10)
    store.set("permanent", 4)

    clock.now = 102.0
    assert store.purge() == 2
    assert store.purge() == 0
    assert store.keys() == ["live", "permanent"]

    # Reopen with an earlier clock so missing keys can't be merely hidden.
    reopened = KVStore(path, clock=FakeClock(100.0))
    assert reopened.keys() == ["live", "permanent"]
    assert reopened.get("live") == 3
    assert reopened.get("permanent") == 4

    clock.now = 110.0
    assert KVStore(path, clock=clock).purge() == 1
    assert KVStore(path, clock=clock).keys() == ["permanent"]


def test_old_json_object_values_are_not_interpreted_as_expiry(tmp_path):
    path = tmp_path / "store.json"
    value = {"value": "payload", "expires_at": 1}
    path.write_text(json.dumps({"expires_at": value}), encoding="utf-8")
    clock = FakeClock()
    store = KVStore(path, clock=clock)

    assert store.get("expires_at") == value
    store.set("temporary", True, ttl=1)
    assert KVStore(path, clock=clock).get("expires_at") == value


@pytest.mark.parametrize(
    ("argument", "expected_json"),
    [
        ('{"items":[1,true]}', '{"items": [1, true]}'),
        ("null", "null"),
        ('"123"', '"123"'),
        ("hello world", '"hello world"'),
        ("[1,]", '"[1,]"'),
        ("NaN", '"NaN"'),
    ],
)
def test_cli_set_and_get(tmp_path, capsys, argument, expected_json):
    db = ["--db", str(tmp_path / "custom.json")]

    assert kvstore.main([*db, "set", "key", argument]) == 0
    assert capsys.readouterr() == ("", "")
    assert kvstore.main([*db, "get", "key"]) == 0
    out, err = capsys.readouterr()
    assert out.endswith("\n")
    assert json.loads(out) == json.loads(expected_json)
    assert err == ""


def test_cli_keys_delete_and_missing(tmp_path, capsys):
    db = ["--db", str(tmp_path / "custom.json")]
    for key in ("app:z", "other", "app:a"):
        assert kvstore.main([*db, "set", key, "0"]) == 0
    assert capsys.readouterr() == ("", "")

    assert kvstore.main([*db, "keys"]) == 0
    assert capsys.readouterr() == ("app:a\napp:z\nother\n", "")
    assert kvstore.main([*db, "keys", "app:"]) == 0
    assert capsys.readouterr() == ("app:a\napp:z\n", "")
    assert kvstore.main([*db, "keys", "no-match"]) == 0
    assert capsys.readouterr() == ("", "")

    assert kvstore.main([*db, "del", "app:a"]) == 0
    assert kvstore.main([*db, "del", "app:a"]) == 1
    assert kvstore.main([*db, "get", "app:a"]) == 1
    assert capsys.readouterr() == ("", "")


def test_cli_ttl(tmp_path, capsys, monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(kvstore, "KVStore", lambda path: KVStore(path, clock=clock))
    db = ["--db", str(tmp_path / "store.json")]

    assert kvstore.main([*db, "set", "temp", "42", "--ttl", "2.5"]) == 0
    assert capsys.readouterr() == ("", "")
    clock.now = 102.0
    assert kvstore.main([*db, "get", "temp"]) == 0
    assert capsys.readouterr() == ("42\n", "")
    clock.now = 102.5
    assert kvstore.main([*db, "get", "temp"]) == 1
    assert kvstore.main([*db, "del", "temp"]) == 1
    assert kvstore.main([*db, "keys"]) == 0
    assert capsys.readouterr() == ("", "")


def test_cli_script_uses_default_db_and_exits_with_command_status(tmp_path):
    script = Path(kvstore.__file__).resolve()

    def run(*args):
        result = subprocess.run(
            [sys.executable, str(script), *args],
            cwd=tmp_path,
            capture_output=True,
            text=True,
        )
        return result.returncode, result.stdout, result.stderr

    assert run("set", "key", "true") == (0, "", "")
    assert (tmp_path / "kv.json").is_file()
    assert run("get", "key") == (0, "true\n", "")
    assert run("get", "absent") == (1, "", "")
