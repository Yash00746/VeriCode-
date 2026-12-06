"""Tiny calculator used by the sample pairs."""

from abc import ABC, abstractmethod


class Shape(ABC):
    @abstractmethod
    def area(self):
        ...


def add(a, b):
    return a + b


def divide(a, b):
    if b == 0:
        raise ValueError("division by zero")
    return a / b


def is_even(n):
    return n % 2 == 0


def multiply(a, b):
    return a * b


def parse_number(text):
    try:
        return float(text)
    except ValueError as exc:
        raise TypeError(f"not a number: {text!r}") from exc
