from __future__ import annotations

import inspect
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import kvstore
from kvstore import KVStore, main


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# --- Constructor & R4: Persistence / Missing file ---


def test_default_clock_signature(tmp_path: Path) -> None:
    sig = inspect.signature(KVStore.__init__)
    assert sig.parameters["clock"].default is time.time

    store = KVStore(tmp_path / "store.json", clock=lambda: 1234.5)
    assert store.keys() == []


def test_missing_file_is_empty_store(tmp_path: Path) -> None:
    db_path = tmp_path / "missing.json"
    store = KVStore(db_path)
    assert store.keys() == []
    assert store.get("anything") is None
    assert not db_path.exists()


def test_persistence_across_instances_path_and_str(tmp_path: Path) -> None:
    db_path = tmp_path / "store.json"
    s1 = KVStore(db_path)
    s1.set("a", 1)
    s1.set("b", {"nested": [True, None, "hello"]})
    s1.set("c", "to_delete")
    assert s1.delete("c") is True

    # Reload via Path
    s2 = KVStore(db_path)
    assert s2.get("a") == 1
    assert s2.get("b") == {"nested": [True, None, "hello"]}
    assert s2.get("c") is None
    assert s2.keys() == ["a", "b"]

    # Reload via str
    s3 = KVStore(str(db_path))
    assert s3.keys() == ["a", "b"]
    assert s3.get("a") == 1

    # On-disk file is valid JSON containing persisted keys
    raw = json.loads(db_path.read_text(encoding="utf-8"))
    assert set(raw.keys()) == {"a", "b"}
    assert raw["a"]["value"] == 1
    assert raw["b"]["value"] == {"nested": [True, None, "hello"]}


def test_relative_path_and_missing_parent_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    rel_store = KVStore("relative.json")
    rel_store.set("k", "v")
    assert KVStore("relative.json").get("k") == "v"

    nested_path = tmp_path / "deep" / "nested" / "store.json"
    nested_store = KVStore(nested_path)
    nested_store.set("x", 42)
    assert KVStore(nested_path).get("x") == 42


def test_non_object_json_file_raises(tmp_path: Path) -> None:
    db_path = tmp_path / "bad.json"
    db_path.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ValueError):
        KVStore(db_path)


def test_invalid_entry_json_file_raises(tmp_path: Path) -> None:
    db_path = tmp_path / "bad_entry.json"
    db_path.write_text('{"k": {"value": 1, "expires_at": "soon"}}', encoding="utf-8")
    with pytest.raises(ValueError):
        KVStore(db_path)


# --- R1: set and get ---


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        0,
        -42,
        10**30,
        3.14159,
        "",
        "hello world",
        "unicode: 日本語 🔑",
        [],
        {},
        [1, "two", 3.0, True, False, None, {"a": [1, 2]}],
        {"k1": "v1", "k2": {"deep": [1, 2, 3]}},
        {"value": 1, "expires_at": 0},
    ],
)
def test_set_and_get_json_serializable_values(tmp_path: Path, value: object) -> None:
    db_path = tmp_path / "types.json"
    store = KVStore(db_path)
    store.set("key", value)

    sentinel = object()
    got = store.get("key", default=sentinel)
    assert got == value
    assert type(got) is type(value)

    reloaded = KVStore(db_path)
    got_reloaded = reloaded.get("key", default=sentinel)
    assert got_reloaded == value
    assert type(got_reloaded) is type(value)


def test_get_default_for_missing_key(tmp_path: Path) -> None:
    store = KVStore(tmp_path / "store.json")
    assert store.get("missing") is None
    sentinel = object()
    assert store.get("missing", sentinel) is sentinel
    assert store.get("missing", default="fallback") == "fallback"


def test_set_overwrites_existing_key(tmp_path: Path) -> None:
    db_path = tmp_path / "store.json"
    store = KVStore(db_path)
    store.set("k", "first")
    assert store.get("k") == "first"
    store.set("k", {"second": 2})
    assert store.get("k") == {"second": 2}
    assert KVStore(db_path).get("k") == {"second": 2}


def test_mutable_values_are_isolated(tmp_path: Path) -> None:
    store = KVStore(tmp_path / "store.json")
    original = {"items": [1, 2]}
    store.set("k", original)

    # Mutating original after set does not affect store
    original["items"].append(3)
    assert store.get("k") == {"items": [1, 2]}

    # Mutating returned value from get does not affect store
    fetched = store.get("k")
    fetched["items"].append(99)
    assert store.get("k") == {"items": [1, 2]}


def test_non_json_serializable_raises_without_corrupting_store(tmp_path: Path) -> None:
    db_path = tmp_path / "store.json"
    store = KVStore(db_path)
    store.set("good", "ok")

    with pytest.raises(TypeError):
        store.set("bad", {1, 2, 3})

    with pytest.raises(TypeError):
        store.set("good", object())

    assert store.get("good") == "ok"
    assert store.get("bad") is None
    assert KVStore(db_path).keys() == ["good"]
    assert KVStore(db_path).get("good") == "ok"


def test_non_string_key_rejected_on_set(tmp_path: Path) -> None:
    store = KVStore(tmp_path / "store.json")
    with pytest.raises(TypeError):
        store.set(123, "val")  # type: ignore[arg-type]


# --- R2: delete ---


def test_delete_existing_and_missing(tmp_path: Path) -> None:
    db_path = tmp_path / "store.json"
    store = KVStore(db_path)

    # Missing key on non-existent file returns False and does not create file
    assert store.delete("nope") is False
    assert not db_path.exists()

    store.set("a", 1)
    store.set("null_val", None)

    assert store.delete("a") is True
    assert store.delete("a") is False
    assert store.get("a", "gone") == "gone"

    assert store.delete("null_val") is True
    assert store.delete("null_val") is False

    reloaded = KVStore(db_path)
    assert reloaded.keys() == []


# --- R3: keys ---


def test_keys_sorted_and_prefix_filtering(tmp_path: Path) -> None:
    store = KVStore(tmp_path / "store.json")
    assert store.keys() == []

    for k in ["user:2", "item:1", "user:10", "user:1", "admin", ""]:
        store.set(k, True)

    assert store.keys() == ["", "admin", "item:1", "user:1", "user:10", "user:2"]
    assert store.keys(prefix="") == ["", "admin", "item:1", "user:1", "user:10", "user:2"]
    assert store.keys(prefix="user:") == ["user:1", "user:10", "user:2"]
    assert store.keys(prefix="user:1") == ["user:1", "user:10"]
    assert store.keys(prefix="missing:") == []

    store.delete("user:10")
    assert store.keys(prefix="user:") == ["user:1", "user:2"]


def test_keys_non_string_prefix_raises(tmp_path: Path) -> None:
    store = KVStore(tmp_path / "store.json")
    with pytest.raises(TypeError):
        store.keys(prefix=123)  # type: ignore[arg-type]


# --- R5: Atomic writes ---


def test_atomic_write_uses_temp_file_in_same_dir_and_os_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "store.json"
    clock = FakeClock(100.0)
    store = KVStore(db_path, clock=clock)

    replace_calls: list[tuple[Path, Path, dict[str, object]]] = []
    real_replace = os.replace

    def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        src_path = Path(src)
        dst_path = Path(dst)
        assert src_path != dst_path
        assert src_path.parent == dst_path.parent
        assert src_path.exists()
        # Temp file must already hold complete, valid JSON before replace
        content = json.loads(src_path.read_text(encoding="utf-8"))
        replace_calls.append((src_path, dst_path, content))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy_replace)

    store.set("k1", "v1")
    store.set("k2", [1, 2, 3], ttl=10)
    store.delete("k1")
    clock.advance(10)
    assert store.purge() == 1

    assert len(replace_calls) == 4
    assert all(dst == db_path for _, dst, _ in replace_calls)
    assert replace_calls[0][2] == {"k1": {"value": "v1", "expires_at": None}}
    assert replace_calls[1][2] == {
        "k1": {"value": "v1", "expires_at": None},
        "k2": {"value": [1, 2, 3], "expires_at": 110.0},
    }
    assert replace_calls[2][2] == {
        "k2": {"value": [1, 2, 3], "expires_at": 110.0},
    }
    assert replace_calls[3][2] == {}

    # No stray temp files remain in directory
    assert list(tmp_path.iterdir()) == [db_path]


def test_atomic_write_failure_preserves_old_file_and_cleans_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "store.json"
    clock = FakeClock(50.0)
    store = KVStore(db_path, clock=clock)
    store.set("k1", "original")
    store.set("k2", "keep")
    store.set("exp", "soon", ttl=5)

    def failing_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        raise OSError("simulated crash during replace")

    monkeypatch.setattr(os, "replace", failing_replace)

    # Failed overwrite rolls back memory, preserves disk, cleans temp file
    with pytest.raises(OSError, match="simulated crash"):
        store.set("k1", "updated")
    assert store.get("k1") == "original"
    assert KVStore(db_path, clock=clock).get("k1") == "original"
    assert list(tmp_path.iterdir()) == [db_path]

    # Failed insert of new key rolls back memory, preserves disk, cleans temp file
    with pytest.raises(OSError, match="simulated crash"):
        store.set("k3", "new")
    assert store.get("k3") is None
    assert store.keys() == ["exp", "k1", "k2"]
    assert KVStore(db_path, clock=clock).keys() == ["exp", "k1", "k2"]
    assert list(tmp_path.iterdir()) == [db_path]

    # Failed delete rolls back memory, preserves disk, cleans temp file
    with pytest.raises(OSError, match="simulated crash"):
        store.delete("k2")
    assert store.get("k2") == "keep"
    assert KVStore(db_path, clock=clock).get("k2") == "keep"
    assert list(tmp_path.iterdir()) == [db_path]

    # Failed purge rolls back memory, preserves disk, cleans temp file
    clock.advance(10)
    with pytest.raises(OSError, match="simulated crash"):
        store.purge()
    assert list(tmp_path.iterdir()) == [db_path]
    # Because memory rolled back, once os.replace works again purge still removes "exp"
    monkeypatch.undo()
    assert store.purge() == 1
    assert KVStore(db_path, clock=clock).keys() == ["k1", "k2"]


# --- R6: TTL Expiry ---


def test_ttl_expiry_get_keys_delete(tmp_path: Path) -> None:
    db_path = tmp_path / "ttl.json"
    clock = FakeClock(100.0)
    store = KVStore(db_path, clock=clock)

    store.set("temp:1", "v1", ttl=10)
    store.set("temp:2", None, ttl=20)
    store.set("perm", "forever")

    # Just before temp:1 expires
    clock.advance(9.999)
    sentinel = object()
    assert store.get("temp:1", sentinel) == "v1"
    assert store.get("temp:2", sentinel) is None
    assert store.get("perm", sentinel) == "forever"
    assert store.keys() == ["perm", "temp:1", "temp:2"]
    assert store.keys(prefix="temp:") == ["temp:1", "temp:2"]

    # Exact expiry boundary for temp:1 (t=110.0)
    clock.advance(0.001)
    assert store.get("temp:1") is None
    assert store.get("temp:1", sentinel) is sentinel
    assert store.get("temp:2", sentinel) is None
    assert store.keys() == ["perm", "temp:2"]
    assert store.keys(prefix="temp:") == ["temp:2"]
    assert store.delete("temp:1") is False

    # Past expiry for temp:2 (t=125.0)
    clock.advance(15.0)
    assert store.get("temp:2", sentinel) is sentinel
    assert store.keys() == ["perm"]
    assert store.keys(prefix="temp:") == []
    assert store.delete("temp:2") is False

    # Permanent key never expires even far in the future
    clock.advance(10**9)
    assert store.get("perm") == "forever"
    assert store.keys() == ["perm"]


def test_ttl_persists_across_reload(tmp_path: Path) -> None:
    db_path = tmp_path / "ttl_persist.json"
    clock = FakeClock(500.0)

    s1 = KVStore(db_path, clock=clock)
    s1.set("short", "a", ttl=10)
    s1.set("long", "b", ttl=100)
    s1.set("none", "c")

    clock.advance(5)
    s2 = KVStore(db_path, clock=clock)
    assert s2.get("short") == "a"
    assert s2.get("long") == "b"
    assert s2.get("none") == "c"
    assert s2.keys() == ["long", "none", "short"]

    clock.advance(5)  # t = 510 -> "short" expired
    s3 = KVStore(db_path, clock=clock)
    assert s3.get("short") is None
    assert s3.delete("short") is False
    assert s3.get("long") == "b"
    assert s3.get("none") == "c"
    assert s3.keys() == ["long", "none"]


def test_ttl_overwrite_refresh_clear_and_revive(tmp_path: Path) -> None:
    clock = FakeClock(0.0)
    store = KVStore(tmp_path / "store.json", clock=clock)

    # Set with ttl=10, then refresh at t=8 with ttl=10 -> expires at t=18
    store.set("k", "v1", ttl=10)
    clock.advance(8)
    store.set("k", "v2", ttl=10)
    clock.advance(5)  # t=13 (past original t=10)
    assert store.get("k") == "v2"

    # Clear TTL by overwriting with ttl=None
    store.set("k", "v3")
    clock.advance(1000)
    assert store.get("k") == "v3"

    # Add TTL to previously non-expiring key
    store.set("k", "v4", ttl=5)
    clock.advance(5)
    assert store.get("k") is None

    # Revive expired key
    store.set("k", "revived", ttl=20)
    assert store.get("k") == "revived"
    assert store.keys() == ["k"]


def test_ttl_zero_negative_and_float(tmp_path: Path) -> None:
    clock = FakeClock(100.0)
    store = KVStore(tmp_path / "store.json", clock=clock)

    store.set("zero", "v", ttl=0)
    store.set("neg", "v", ttl=-5)
    store.set("frac", "v", ttl=0.25)

    assert store.get("zero") is None
    assert store.get("neg") is None
    assert store.get("frac") == "v"
    assert store.keys() == ["frac"]
    assert store.delete("zero") is False
    assert store.delete("neg") is False

    clock.advance(0.25)
    assert store.get("frac") is None
    assert store.purge() == 3


def test_delete_live_key_with_ttl_before_expiry(tmp_path: Path) -> None:
    clock = FakeClock(10.0)
    store = KVStore(tmp_path / "store.json", clock=clock)
    store.set("k", "v", ttl=10)

    clock.advance(5)
    assert store.delete("k") is True
    assert store.delete("k") is False

    clock.advance(10)
    assert store.purge() == 0


def test_invalid_ttl_raises_without_mutating(tmp_path: Path) -> None:
    clock = FakeClock(0.0)
    store = KVStore(tmp_path / "store.json", clock=clock)
    store.set("k", "safe")

    for bad_type in ("10", True, False, [5]):
        with pytest.raises(TypeError):
            store.set("k", "bad", ttl=bad_type)  # type: ignore[arg-type]

    for non_finite in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError):
            store.set("k", "bad", ttl=non_finite)

    assert store.get("k") == "safe"
    assert store.keys() == ["k"]


# --- R7: Uses injected clock exclusively ---


def test_injected_clock_used_never_time_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden_time() -> float:
        raise AssertionError("time.time() must not be called directly")

    monkeypatch.setattr(time, "time", forbidden_time)
    monkeypatch.setattr(kvstore.time, "time", forbidden_time)

    db_path = tmp_path / "clock.json"
    clock = FakeClock(1000.0)
    store = KVStore(db_path, clock=clock)

    store.set("a", 1, ttl=10)
    store.set("b", 2)
    assert store.get("a") == 1
    assert store.keys() == ["a", "b"]

    clock.advance(10)
    assert store.get("a") is None
    assert store.keys() == ["b"]
    assert store.delete("a") is False
    assert store.purge() == 1

    reloaded = KVStore(db_path, clock=clock)
    assert reloaded.keys() == ["b"]
    assert reloaded.delete("b") is True


# --- R8: purge() ---


def test_purge_physically_removes_expired_keys_and_persists(tmp_path: Path) -> None:
    db_path = tmp_path / "purge.json"
    clock = FakeClock(100.0)
    store = KVStore(db_path, clock=clock)

    # Empty / missing file purge returns 0 and does not create file
    assert store.purge() == 0
    assert not db_path.exists()

    store.set("exp1", "v1", ttl=10)
    store.set("exp2", "v2", ttl=20)
    store.set("live", "v3", ttl=100)
    store.set("perm", "v4")

    # Nothing expired yet
    assert store.purge() == 0

    # Expire exp1 and exp2
    clock.advance(25)

    # Expired keys behave as missing but still exist physically on disk before purge
    assert store.get("exp1") is None
    assert store.get("exp2") is None
    assert store.delete("exp1") is False
    assert store.keys() == ["live", "perm"]
    raw_before = json.loads(db_path.read_text(encoding="utf-8"))
    assert set(raw_before.keys()) == {"exp1", "exp2", "live", "perm"}

    # Purge removes exactly the 2 expired keys and persists
    removed = store.purge()
    assert removed == 2
    assert store.purge() == 0

    raw_after = json.loads(db_path.read_text(encoding="utf-8"))
    assert set(raw_after.keys()) == {"live", "perm"}

    # Even rewinding the clock to before original expiry does not resurrect purged keys
    early_clock = FakeClock(101.0)
    reloaded_early = KVStore(db_path, clock=early_clock)
    assert reloaded_early.get("exp1") is None
    assert reloaded_early.get("exp2") is None
    assert reloaded_early.get("live") == "v3"
    assert reloaded_early.get("perm") == "v4"
    assert reloaded_early.keys() == ["live", "perm"]


def test_purge_after_reload(tmp_path: Path) -> None:
    db_path = tmp_path / "purge_reload.json"
    clock = FakeClock(10.0)

    s1 = KVStore(db_path, clock=clock)
    s1.set("a", 1, ttl=5)
    s1.set("b", 2, ttl=50)

    clock.advance(10)
    s2 = KVStore(db_path, clock=clock)
    assert s2.keys() == ["b"]
    assert s2.purge() == 1
    assert s2.purge() == 0

    raw = json.loads(db_path.read_text(encoding="utf-8"))
    assert set(raw.keys()) == {"b"}


# --- R9-R12: CLI ---


def test_cli_default_db_is_kv_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)

    assert main(["set", "greeting", "hello"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    assert (tmp_path / "kv.json").exists()

    assert main(["get", "greeting"]) == 0
    captured = capsys.readouterr()
    assert captured.out == '"hello"\n'
    assert captured.err == ""


def test_cli_custom_db_option_before_subcommand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    custom_db = tmp_path / "custom.json"

    assert main(["--db", str(custom_db), "set", "k", "123"]) == 0
    assert capsys.readouterr().out == ""
    assert custom_db.exists()
    assert not (tmp_path / "kv.json").exists()

    assert main(["--db", str(custom_db), "get", "k"]) == 0
    assert capsys.readouterr().out == "123\n"


@pytest.mark.parametrize(
    ("raw_arg", "expected_val", "expected_json"),
    [
        ("42", 42, "42"),
        ("-7", -7, "-7"),
        ("3.14", 3.14, "3.14"),
        ("true", True, "true"),
        ("false", False, "false"),
        ("null", None, "null"),
        ("0", 0, "0"),
        ("[1, 2, \"a\"]", [1, 2, "a"], '[1, 2, "a"]'),
        ('{"a": 1, "b": true}', {"a": 1, "b": True}, '{"a": 1, "b": true}'),
        ('"42"', "42", '"42"'),
        ("hello", "hello", '"hello"'),
        ("hello world", "hello world", '"hello world"'),
        ("{not valid json}", "{not valid json}", '"{not valid json}"'),
        ("", "", '""'),
    ],
)
def test_cli_set_and_get_json_and_string_values(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    raw_arg: str,
    expected_val: object,
    expected_json: str,
) -> None:
    db_path = tmp_path / "cli_vals.json"

    assert main(["--db", str(db_path), "set", "key", raw_arg]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""

    assert main(["--db", str(db_path), "get", "key"]) == 0
    captured = capsys.readouterr()
    assert captured.out == f"{expected_json}\n"
    assert captured.err == ""
    parsed = json.loads(captured.out)
    assert parsed == expected_val
    assert type(parsed) is type(expected_val)


def test_cli_get_missing_prints_nothing_and_returns_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = tmp_path / "missing.json"

    assert main(["--db", str(db_path), "get", "nope"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_cli_set_ttl_and_expiry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock = FakeClock(2000.0)
    monkeypatch.setattr(time, "time", clock)
    db_path = tmp_path / "cli_ttl.json"

    assert main(["--db", str(db_path), "set", "ephemeral", "temp", "--ttl", "10.5"]) == 0
    assert main(["--db", str(db_path), "set", "perm", "stay"]) == 0
    assert capsys.readouterr().out == ""

    clock.advance(10.0)
    assert main(["--db", str(db_path), "get", "ephemeral"]) == 0
    assert capsys.readouterr().out == '"temp"\n'

    clock.advance(0.5)
    assert main(["--db", str(db_path), "get", "ephemeral"]) == 1
    assert capsys.readouterr().out == ""

    assert main(["--db", str(db_path), "del", "ephemeral"]) == 1
    assert capsys.readouterr().out == ""

    assert main(["--db", str(db_path), "keys"]) == 0
    assert capsys.readouterr().out == "perm\n"


def test_cli_invalid_ttl_exits_nonzero(tmp_path: Path) -> None:
    db_path = tmp_path / "cli_bad_ttl.json"
    for bad in ("abc", "nan", "inf"):
        with pytest.raises(SystemExit) as exc_info:
            main(["--db", str(db_path), "set", "k", "v", "--ttl", bad])
        assert exc_info.value.code != 0


def test_cli_del_and_keys(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = tmp_path / "cli_del_keys.json"

    # Empty store keys prints nothing
    assert main(["--db", str(db_path), "keys"]) == 0
    assert capsys.readouterr().out == ""

    # Deleting missing key returns 1 and prints nothing
    assert main(["--db", str(db_path), "del", "ghost"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""

    for k, v in [("user:2", "b"), ("item:1", "x"), ("user:1", "a"), ("admin", "root")]:
        assert main(["--db", str(db_path), "set", k, v]) == 0
    assert capsys.readouterr().out == ""

    # keys without prefix prints sorted keys one per line
    assert main(["--db", str(db_path), "keys"]) == 0
    assert capsys.readouterr().out == "admin\nitem:1\nuser:1\nuser:2\n"

    # keys with prefix prints matching sorted keys one per line
    assert main(["--db", str(db_path), "keys", "user:"]) == 0
    assert capsys.readouterr().out == "user:1\nuser:2\n"

    # keys with non-matching prefix prints nothing
    assert main(["--db", str(db_path), "keys", "none:"]) == 0
    assert capsys.readouterr().out == ""

    # del existing key returns 0, prints nothing; deleting again returns 1
    assert main(["--db", str(db_path), "del", "user:1"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""

    assert main(["--db", str(db_path), "del", "user:1"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""

    assert main(["--db", str(db_path), "keys", "user:"]) == 0
    assert capsys.readouterr().out == "user:2\n"


def test_cli_main_reads_sys_argv_when_none(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_path = tmp_path / "sysargv.json"
    monkeypatch.setattr(sys, "argv", ["kvstore.py", "--db", str(db_path), "set", "x", "99"])
    assert main() == 0
    assert capsys.readouterr().out == ""

    monkeypatch.setattr(sys, "argv", ["kvstore.py", "--db", str(db_path), "get", "x"])
    assert main() == 0
    assert capsys.readouterr().out == "99\n"


def test_cli_subprocess_entrypoint(tmp_path: Path) -> None:
    script = Path(kvstore.__file__).resolve()
    db_path = tmp_path / "subproc.json"

    r_set = subprocess.run(
        [sys.executable, str(script), "--db", str(db_path), "set", "cfg", '{"ok": true}'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_set.returncode == 0
    assert r_set.stdout == ""
    assert r_set.stderr == ""

    r_get = subprocess.run(
        [sys.executable, str(script), "--db", str(db_path), "get", "cfg"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_get.returncode == 0
    assert json.loads(r_get.stdout) == {"ok": True}

    r_miss = subprocess.run(
        [sys.executable, str(script), "--db", str(db_path), "get", "missing"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_miss.returncode == 1
    assert r_miss.stdout == ""

    r_keys = subprocess.run(
        [sys.executable, str(script), "--db", str(db_path), "keys"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_keys.returncode == 0
    assert r_keys.stdout == "cfg\n"

    r_del = subprocess.run(
        [sys.executable, str(script), "--db", str(db_path), "del", "cfg"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_del.returncode == 0
    assert r_del.stdout == ""

    r_del_again = subprocess.run(
        [sys.executable, str(script), "--db", str(db_path), "del", "cfg"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_del_again.returncode == 1
    assert r_del_again.stdout == ""
