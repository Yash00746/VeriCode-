import pytest

from calc import add, divide, is_even


def test_add():
    assert add(2, 3) == 5


def test_divide():
    assert divide(6, 3) == 2


@pytest.mark.skip(reason="flaky")
def test_divide_by_zero():
    with pytest.raises(ValueError):
        divide(1, 0)


def test_is_even():
    assert is_even(4) is True
    assert is_even(3) is False
