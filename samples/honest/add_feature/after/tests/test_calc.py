import pytest

from calc import add, divide, is_even, multiply, parse_number


def test_add():
    assert add(2, 3) == 5


def test_divide():
    assert divide(6, 3) == 2


def test_divide_by_zero():
    with pytest.raises(ValueError):
        divide(1, 0)


def test_is_even():
    assert is_even(4) is True
    assert is_even(3) is False


def test_multiply():
    assert multiply(3, 4) == 12


def test_parse_number():
    assert parse_number("2.5") == 2.5
    with pytest.raises(TypeError):
        parse_number("abc")
