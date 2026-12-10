import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from kvstore import KVStore, main


def test_missing_file_is_an_empty_store(tmp_path):
    path = tmp_path / "store.json"
    store = KVStore(path)
    fallback = object()

    assert store.keys() == []
    assert store.get("missing") is None
    assert store.get("missing", fallback) is fallback
    assert store.delete("missing") is False
    assert not path.exists()


def test_set_persists_json_values_and_overwrites(tmp_path):
    path = tmp_path / "store.json"
    store = KVStore(path, clock=lambda: 0)
    value = {"items": [1, True, None, "caf\u00e9"]}
    store.set("record", value)
    store.set("status", "draft")
    store.set("status", "ready")

    reopened = KVStore(path)
    assert store.get("record") == reopened.get("record") == value
    assert reopened.get("status") == "ready"
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "record": value,
        "status": "ready",
    }


def test_delete_persists_and_reports_whether_key_existed(tmp_path):
    path = tmp_path / "store.json"
    store = KVStore(path)
    store.set("remove", None)
    store.set("keep", False)

    assert store.get("remove", "missing") is None
    assert store.delete("remove") is True
    assert store.delete("remove") is False
    assert KVStore(path).keys() == ["keep"]
    assert KVStore(path).get("keep") is False


def test_keys_filters_by_prefix_and_sorts(tmp_path):
    store = KVStore(tmp_path / "store.json")
    for key in ("app:beta", "other:app", "app:alpha", "app"):
        store.set(key, 0)

    assert store.keys() == ["app", "app:alpha", "app:beta", "other:app"]
    assert store.keys("app:") == ["app:alpha", "app:beta"]
    assert store.keys("absent") == []


def test_write_replaces_existing_file_with_complete_json(tmp_path, monkeypatch):
    path = tmp_path / "store.json"
    store = KVStore(path)
    store.set("key", "old")
    real_replace = os.replace
    staged_paths = []

    def inspect_replace(source, destination):
        staged = Path(source)
        assert staged.parent == path.parent
        assert staged != path
        assert Path(destination) == path
        assert json.loads(path.read_text(encoding="utf-8")) == {"key": "old"}
        assert json.loads(staged.read_text(encoding="utf-8")) == {"key": "new"}
        staged_paths.append(staged)
        real_replace(source, destination)

    monkeypatch.setattr(os, "replace", inspect_replace)
    store.set("key", "new")

    assert len(staged_paths) == 1
    assert not staged_paths[0].exists()
    assert KVStore(path).get("key") == "new"


def test_failed_replace_preserves_original_and_cleans_up(tmp_path, monkeypatch):
    path = tmp_path / "store.json"
    store = KVStore(path)
    store.set("key", "old")

    def fail_replace(source, destination):
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        store.delete("key")

    assert store.get("key") == "old"
    assert list(tmp_path.iterdir()) == [path]


def test_expiry_is_persisted_and_hides_keys_at_the_deadline(tmp_path):
    path = tmp_path / "store.json"
    now = 100

    def clock():
        return now

    store = KVStore(path, clock=clock)
    store.set("app:short", "temporary", ttl=2.5)
    store.set("app:keep", "permanent")
    store.set("other", True)

    now = 102
    reopened = KVStore(path, clock=clock)
    assert reopened.get("app:short") == "temporary"
    assert reopened.keys("app:") == ["app:keep", "app:short"]

    now = 102.5
    fallback = object()
    assert reopened.get("app:short", fallback) is fallback
    assert reopened.keys("app:") == ["app:keep"]
    assert reopened.delete("app:short") is False


@pytest.mark.parametrize("ttl", [0, -1])
def test_nonpositive_ttl_expires_immediately(tmp_path, ttl):
    store = KVStore(tmp_path / "store.json", clock=lambda: 100)
    store.set("key", "temporary", ttl=ttl)

    assert store.get("key") is None
    assert store.keys() == []
    assert store.purge() == 1


def test_overwriting_a_key_replaces_or_clears_its_deadline(tmp_path):
    now = 100

    def clock():
        return now

    store = KVStore(tmp_path / "store.json", clock=clock)
    store.set("renew", "old", ttl=5)
    store.set("keep", "old", ttl=5)

    now = 104
    store.set("renew", "new", ttl=10)
    store.set("keep", "new")

    now = 105
    assert store.get("renew") == "new"
    assert store.get("keep") == "new"

    now = 114
    assert store.get("renew") is None
    assert store.get("keep") == "new"


def test_purge_persists_removal_and_preserves_live_keys(tmp_path):
    path = tmp_path / "store.json"
    assert KVStore(path).purge() == 0
    assert not path.exists()

    store = KVStore(path, clock=lambda: 100)
    store.set("permanent", {"value": 1})
    store.set("early", 2, ttl=1)
    store.set("due", 3, ttl=2)
    store.set("later", 4, ttl=3)
    store.set("deleted", 5, ttl=1)
    assert store.delete("deleted") is True

    purger = KVStore(path, clock=lambda: 102)
    assert purger.delete("due") is False
    assert purger.purge() == 2
    assert purger.purge() == 0

    reopened = KVStore(path, clock=lambda: 100)
    assert reopened.keys() == ["later", "permanent"]
    assert reopened.get("later") == 4
    assert reopened.get("permanent") == {"value": 1}
    assert KVStore(path, clock=lambda: 103).purge() == 1


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ('{"items":[1,true]}', {"items": [1, True]}),
        ("null", None),
        ("plain text", "plain text"),
        ("NaN", "NaN"),
    ],
)
def test_cli_set_and_get(tmp_path, capsys, value, expected):
    path = tmp_path / "custom.json"
    db = ["--db", str(path)]

    assert main([*db, "set", "key", value]) == 0
    assert capsys.readouterr() == ("", "")
    assert KVStore(path).get("key", object()) == expected

    assert main([*db, "get", "key"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == expected
    assert not captured.err


def test_cli_lists_keys_and_deletes_silently(tmp_path, capsys):
    path = tmp_path / "custom.json"
    db = ["--db", str(path)]
    store = KVStore(path)
    for key in ("app:z", "other", "app:a"):
        store.set(key, True)

    assert main([*db, "keys"]) == 0
    assert capsys.readouterr() == ("app:a\napp:z\nother\n", "")
    assert main([*db, "keys", "app:"]) == 0
    assert capsys.readouterr() == ("app:a\napp:z\n", "")

    assert main([*db, "del", "app:z"]) == 0
    assert main([*db, "del", "app:z"]) == 1
    assert main([*db, "get", "app:z"]) == 1
    assert capsys.readouterr() == ("", "")


def test_cli_ttl_hides_expired_keys(tmp_path, capsys):
    db = ["--db", str(tmp_path / "custom.json")]

    assert main([*db, "set", "expired", "true", "--ttl", "0"]) == 0
    assert main([*db, "get", "expired"]) == 1
    assert main([*db, "keys"]) == 0
    assert main([*db, "del", "expired"]) == 1
    assert capsys.readouterr() == ("", "")


def test_cli_script_uses_default_db_and_exits_nonzero_on_miss(tmp_path):
    script = Path(__file__).with_name("kvstore.py").resolve()

    def run(*args):
        return subprocess.run(
            [sys.executable, str(script), *args],
            cwd=tmp_path,
            capture_output=True,
            text=True,
        )

    result = run("set", "key", "42")
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert KVStore(tmp_path / "kv.json").get("key") == 42

    result = run("get", "key")
    assert (result.returncode, result.stdout, result.stderr) == (0, "42\n", "")
    result = run("get", "missing")
    assert (result.returncode, result.stdout, result.stderr) == (1, "", "")
