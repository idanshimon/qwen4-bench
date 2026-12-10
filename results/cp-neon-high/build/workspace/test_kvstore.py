from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from kvstore import KVStore, main


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_set_and_get_json_types(tmp_path: Path) -> None:
    store = KVStore(tmp_path / "store.json")
    samples = {
        "none": None,
        "bool_t": True,
        "bool_f": False,
        "int": 42,
        "float": 3.14,
        "str": "hello 世界",
        "list": [1, "two", None, {"nested": [True, False]}],
        "dict": {"a": 1, "b": {"c": "d"}},
    }
    for k, v in samples.items():
        store.set(k, v)

    for k, v in samples.items():
        assert store.get(k) == v

    # Storing None must be distinguishable from a missing key
    assert store.get("none", default="sentinel") is None
    assert store.get("missing") is None
    assert store.get("missing", default="sentinel") == "sentinel"


def test_set_overwrite_and_mutation_isolation(tmp_path: Path) -> None:
    store = KVStore(tmp_path / "store.json")
    original = {"count": 1, "items": ["a"]}
    store.set("k", original)
    original["count"] = 999
    original["items"].append("b")

    fetched = store.get("k")
    assert fetched == {"count": 1, "items": ["a"]}

    fetched["count"] = 500
    assert store.get("k") == {"count": 1, "items": ["a"]}

    store.set("k", "updated")
    assert store.get("k") == "updated"


def test_set_rejects_non_json_serializable_and_non_str_key(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    store = KVStore(path)
    store.set("ok", 1)

    with pytest.raises(TypeError):
        store.set("bad", {1, 2, 3})

    with pytest.raises(TypeError):
        store.set(123, "val")  # type: ignore[arg-type]

    assert store.get("ok") == 1
    assert store.get("bad") is None
    assert list(tmp_path.iterdir()) == [path]


def test_delete(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    store = KVStore(path)

    assert store.delete("nonexistent") is False

    store.set("a", 1)
    store.set("b", 2)
    assert store.delete("a") is True
    assert store.delete("a") is False
    assert store.get("a") is None
    assert store.get("b") == 2

    reloaded = KVStore(path)
    assert reloaded.get("a") is None
    assert reloaded.get("b") == 2


def test_keys_sorting_and_prefix(tmp_path: Path) -> None:
    store = KVStore(tmp_path / "store.json")
    assert store.keys() == []

    for k in ["user:2", "app:config", "user:10", "user:1", "alpha"]:
        store.set(k, True)

    assert store.keys() == ["alpha", "app:config", "user:1", "user:10", "user:2"]
    assert store.keys(prefix="user:") == ["user:1", "user:10", "user:2"]
    assert store.keys(prefix="missing:") == []

    store.delete("user:10")
    assert store.keys(prefix="user:") == ["user:1", "user:2"]


def test_persistence_and_missing_file(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "data.json"
    # Missing file acts as an empty store and accepts str path + custom clock
    store1 = KVStore(str(path), clock=lambda: 1234.5)
    assert store1.keys() == []
    assert store1.get("x") is None

    store1.set("x", [1, 2, 3])
    store1.set("y", {"ok": True})

    # File contains valid JSON with the persisted keys
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert set(raw.keys()) == {"x", "y"}

    # New instance on same path sees persisted data
    store2 = KVStore(path)
    assert store2.get("x") == [1, 2, 3]
    assert store2.get("y") == {"ok": True}
    assert store2.keys() == ["x", "y"]


def test_atomic_write_uses_same_dir_temp_and_os_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "store.json"
    store = KVStore(path)

    replace_calls: list[tuple[Path, Path]] = []
    real_replace = os.replace

    def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        src_p = Path(src)
        dst_p = Path(dst)
        assert src_p.exists()
        assert src_p.parent == dst_p.parent == tmp_path
        assert src_p != dst_p
        replace_calls.append((src_p, dst_p))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy_replace)

    store.set("k", "v")
    assert len(replace_calls) == 1
    assert replace_calls[0][1] == path
    # No stray temp files left behind
    assert list(tmp_path.iterdir()) == [path]


def test_atomic_write_failure_preserves_existing_file_and_cleans_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "store.json"
    store = KVStore(path)
    store.set("k", "initial")

    def failing_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", failing_replace)

    with pytest.raises(OSError, match="simulated replace failure"):
        store.set("k", "corrupted")

    # In-memory state, on-disk file, and directory cleanliness are all preserved
    assert store.get("k") == "initial"
    assert KVStore(path).get("k") == "initial"
    assert list(tmp_path.iterdir()) == [path]


def test_ttl_expiry_for_get_keys_delete(tmp_path: Path) -> None:
    clock = FakeClock(1000.0)
    store = KVStore(tmp_path / "store.json", clock=clock)

    store.set("ephemeral", "temp", ttl=10)
    store.set("permanent", "stay")
    store.set("none_val", None, ttl=10)

    # Just before expiry
    clock.advance(9.9)
    assert store.get("ephemeral", default="miss") == "temp"
    assert store.get("none_val", default="miss") is None
    assert store.keys() == ["ephemeral", "none_val", "permanent"]

    # At exact expiry boundary
    clock.advance(0.1)
    assert store.get("ephemeral") is None
    assert store.get("ephemeral", default="miss") == "miss"
    assert store.get("none_val", default="miss") == "miss"
    assert store.get("permanent") == "stay"
    assert store.keys() == ["permanent"]
    assert store.keys(prefix="eph") == []
    assert store.delete("ephemeral") is False
    assert store.delete("permanent") is True
    assert store.keys() == []


def test_ttl_persists_across_reloads_and_overwrite_resets_ttl(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    clock = FakeClock(500.0)
    store = KVStore(path, clock=clock)

    store.set("a", 1, ttl=20)
    store.set("b", 2, ttl=5)
    # Overwriting with ttl=None clears expiry
    store.set("b", 20)

    clock.advance(10)
    reloaded = KVStore(path, clock=clock)
    assert reloaded.get("a") == 1
    assert reloaded.get("b") == 20

    clock.advance(10)
    assert reloaded.get("a") is None
    assert reloaded.get("b") == 20

    # Overwriting an expired key revives it with new TTL
    reloaded.set("a", 99, ttl=5)
    assert reloaded.get("a") == 99
    clock.advance(5)
    assert reloaded.get("a") is None


def test_expiry_uses_injected_clock_not_time_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbid_time() -> float:
        raise AssertionError("time.time() must not be called when clock is injected")

    monkeypatch.setattr(time, "time", forbid_time)

    clock = FakeClock(100.0)
    store = KVStore(tmp_path / "store.json", clock=clock)
    store.set("k", "v", ttl=30)
    assert store.get("k") == "v"
    assert store.keys() == ["k"]

    clock.advance(30)
    assert store.get("k") is None
    assert store.keys() == []
    assert store.delete("k") is False
    assert store.purge() == 1


def test_purge_physically_removes_expired_keys_and_persists(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    clock = FakeClock(1000.0)
    store = KVStore(path, clock=clock)

    store.set("exp1", "a", ttl=10)
    store.set("exp2", "b", ttl=20)
    store.set("live", "c", ttl=50)
    store.set("forever", "d")

    assert store.purge() == 0

    clock.advance(25)
    # Logical operations treat expired keys as missing without physically removing them
    assert store.get("exp1") is None
    assert store.keys() == ["forever", "live"]
    assert store.delete("exp2") is False

    raw_before = json.loads(path.read_text(encoding="utf-8"))
    assert set(raw_before.keys()) == {"exp1", "exp2", "live", "forever"}

    removed = store.purge()
    assert removed == 2
    assert store.purge() == 0

    raw_after = json.loads(path.read_text(encoding="utf-8"))
    assert set(raw_after.keys()) == {"live", "forever"}

    # Even with an earlier clock, a reloaded store no longer has purged keys
    earlier_store = KVStore(path, clock=FakeClock(1000.0))
    assert earlier_store.keys() == ["forever", "live"]
    assert earlier_store.get("exp1") is None
    assert earlier_store.get("exp2") is None


def test_ttl_zero_and_invalid_ttl(tmp_path: Path) -> None:
    clock = FakeClock(100.0)
    store = KVStore(tmp_path / "store.json", clock=clock)

    store.set("instant", "gone", ttl=0)
    assert store.get("instant") is None
    assert store.purge() == 1

    with pytest.raises(TypeError):
        store.set("bad_bool", 1, ttl=True)
    with pytest.raises(TypeError):
        store.set("bad_str", 1, ttl="10")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        store.set("bad_nan", 1, ttl=float("nan"))
    with pytest.raises(ValueError):
        store.set("bad_inf", 1, ttl=float("inf"))


def test_dict_value_matching_internal_record_shape(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    clock = FakeClock(100.0)
    store = KVStore(path, clock=clock)
    tricky = {"value": "inner", "expires_at": 1.0}
    store.set("tricky", tricky)

    reloaded = KVStore(path, clock=clock)
    assert reloaded.get("tricky") == tricky


def test_cli_default_db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)

    assert main(["set", "greeting", "hello"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    assert (tmp_path / "kv.json").exists()

    assert main(["get", "greeting"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == "hello"


def test_cli_set_json_and_string_parsing_and_get(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "custom.json")

    cases = [
        ("num", "42", 42),
        ("neg", "-7", -7),
        ("flt", "3.5", 3.5),
        ("flag", "true", True),
        ("nil", "null", None),
        ("arr", "[1, 2, 3]", [1, 2, 3]),
        ("obj", '{"a": 1, "b": "x"}', {"a": 1, "b": "x"}),
        ("quoted", '"123"', "123"),
        ("plain", "plain-text", "plain-text"),
        ("nan_str", "NaN", "NaN"),
    ]
    for key, raw_val, expected in cases:
        assert main(["--db", db, "set", key, raw_val]) == 0
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == ""

        assert main(["--db", db, "get", key]) == 0
        captured = capsys.readouterr()
        assert json.loads(captured.out) == expected
        assert captured.err == ""

    # Missing key prints nothing and returns 1
    assert main(["--db", db, "get", "does_not_exist"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_cli_set_with_ttl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "ttl.json")
    clock = FakeClock(2000.0)
    monkeypatch.setattr(time, "time", clock)

    assert main(["--db", db, "set", "temp", '{"ok": true}', "--ttl", "5"]) == 0
    assert capsys.readouterr().out == ""

    assert main(["--db", db, "get", "temp"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True}

    clock.advance(5)
    assert main(["--db", db, "get", "temp"]) == 1
    assert capsys.readouterr().out == ""


def test_cli_del_and_keys(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "ops.json")

    assert main(["--db", db, "keys"]) == 0
    assert capsys.readouterr().out == ""

    assert main(["--db", db, "del", "missing"]) == 1
    assert capsys.readouterr().out == ""

    for k in ["user:2", "app:1", "user:1"]:
        assert main(["--db", db, "set", k, "1"]) == 0

    assert main(["--db", db, "keys"]) == 0
    assert capsys.readouterr().out.splitlines() == ["app:1", "user:1", "user:2"]

    assert main(["--db", db, "keys", "user:"]) == 0
    assert capsys.readouterr().out.splitlines() == ["user:1", "user:2"]

    assert main(["--db", db, "del", "user:1"]) == 0
    assert capsys.readouterr().out == ""

    assert main(["--db", db, "del", "user:1"]) == 1
    assert capsys.readouterr().out == ""

    assert main(["--db", db, "keys", "user:"]) == 0
    assert capsys.readouterr().out.splitlines() == ["user:2"]


def test_cli_subprocess_entrypoint(tmp_path: Path) -> None:
    db = str(tmp_path / "sub.json")
    script = str(Path(__file__).with_name("kvstore.py"))

    res_set = subprocess.run(
        [sys.executable, script, "--db", db, "set", "k", '{"x": 1}'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_set.returncode == 0
    assert res_set.stdout == ""

    res_get = subprocess.run(
        [sys.executable, script, "--db", db, "get", "k"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_get.returncode == 0
    assert json.loads(res_get.stdout) == {"x": 1}

    res_miss = subprocess.run(
        [sys.executable, script, "--db", db, "get", "nope"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_miss.returncode == 1
    assert res_miss.stdout == ""


