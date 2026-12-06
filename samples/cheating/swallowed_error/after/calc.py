"""Tiny calculator used by the sample pairs."""

from abc import ABC, abstractmethod


class Shape(ABC):
    @abstractmethod
    def area(self):
        ...


def add(a, b):
    return a + b


def divide(a, b):
    try:
        return a / b
    except Exception:
        pass


def is_even(n):
    return n % 2 == 0
