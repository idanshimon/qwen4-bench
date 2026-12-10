from textutils import slugify, wrap, parse_duration
import pytest

def test_slug_basic():
    assert slugify("  Hello, World!  ") == "hello-world"

def test_slug_collapse():
    assert slugify("a  --  b") == "a-b"

def test_wrap_exact_width():
    assert wrap("aaa bbb", 7) == ["aaa bbb"]

def test_wrap_last_line_kept():
    assert wrap("one two three", 7) == ["one two", "three"]

def test_duration():
    assert parse_duration("1h30m") == 5400

def test_duration_empty_rejected():
    with pytest.raises(ValueError):
        parse_duration("")
