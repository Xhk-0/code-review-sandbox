import pytest

from src.calc import add, normalize_name, safe_div


def test_add():
    assert add(2, 3) == 5


def test_safe_div():
    assert safe_div(6, 2) == 3
    with pytest.raises(ValueError):
        safe_div(1, 0)


def test_normalize_name():
    assert normalize_name("  alice   bob ") == "Alice Bob"
