"""Exact numbers of the form a + bφ, where φ = (1 + √5) / 2 is the golden
ratio and a and b are fractions.

The matrices of the icosahedron's symmetries have entries like these, so with
them tools/point_groups.py can work out the symmetry groups exactly. Two
matrices are then the same exactly when they are equal, so they can go into
sets and dicts as they are, without rounding.

They add, subtract, multiply and divide like the numbers built into Python,
and mix with ints and Fractions, but not with floats, which would lose the
exactness. Every result has the same form again, because φ² = φ + 1:

    >>> PHI * PHI
    Golden(1 + φ)
    >>> 1 / PHI
    Golden(-1 + φ)
    >>> (2 * PHI - 1) ** 2  # √5 squared
    Golden(5)
"""

from __future__ import annotations

from fractions import Fraction
from functools import total_ordering, wraps
from math import sqrt
from typing import Callable, TypeVar

T = TypeVar('T')


def golden(value: object) -> Golden:
    """The value as a Golden number, or NotImplemented for a value that has no
    exact one, such as a float."""
    if isinstance(value, Golden):
        return value
    if isinstance(value, (int, Fraction)):
        return Golden(value)
    return NotImplemented


def exact_operand(method: Callable[[Golden, Golden], T]) -> Callable[[Golden, object], T]:
    """Lets an operator method take an int or a Fraction as its other operand.
    For anything else it returns NotImplemented, which tells Python to try the
    other operand's method, and if that fails too, to report the operation as
    unsupported."""

    @wraps(method)
    def with_exact_operand(self: Golden, other: object) -> T:
        other = golden(other)
        if other is NotImplemented:
            return NotImplemented
        return method(self, other)

    return with_exact_operand


@total_ordering
class Golden:
    """The number a + bφ."""

    __slots__ = ('a', 'b')

    def __init__(self, a: int | Fraction = 0, b: int | Fraction = 0) -> None:
        # The arithmetic below passes Fractions, which need no converting.
        self.a = a if type(a) is Fraction else Fraction(a)
        self.b = b if type(b) is Fraction else Fraction(b)

    @exact_operand
    def __add__(self, other: Golden) -> Golden:
        return Golden(self.a + other.a, self.b + other.b)

    __radd__ = __add__

    def __neg__(self) -> Golden:
        return Golden(-self.a, -self.b)

    @exact_operand
    def __sub__(self, other: Golden) -> Golden:
        return self + -other

    @exact_operand
    def __rsub__(self, other: Golden) -> Golden:
        return other + -self

    @exact_operand
    def __mul__(self, other: Golden) -> Golden:
        # (a + bφ)(c + dφ) = ac + (ad + bc)φ + bdφ², and φ² = 1 + φ.
        a, b, c, d = self.a, self.b, other.a, other.b
        return Golden(a * c + b * d, a * d + b * c + b * d)

    __rmul__ = __mul__

    def conjugate(self) -> Golden:
        """The number with φ swapped for the other root of x² = x + 1, which is
        1 - φ. A number times its conjugate is a fraction, its norm."""
        return Golden(self.a + self.b, -self.b)

    def norm(self) -> Fraction:
        return self.a * self.a + self.a * self.b - self.b * self.b

    @exact_operand
    def __truediv__(self, other: Golden) -> Golden:
        # The norm is only 0 for 0, since √5 is irrational, so Fraction raises
        # ZeroDivisionError just when it should.
        return self * other.conjugate() * Fraction(1, other.norm())

    @exact_operand
    def __rtruediv__(self, other: Golden) -> Golden:
        return other / self

    def __pow__(self, exponent: int) -> Golden:
        if exponent < 0:
            return 1 / self**-exponent
        result = Golden(1)
        for _ in range(exponent):
            result *= self
        return result

    def sign(self) -> int:
        """-1, 0 or 1 as the number is negative, zero or positive. It is
        (p + q√5) / 2 with p = 2a + b and q = b. Its sign is clear when p and q
        have the same sign, and otherwise it is the sign of whichever of p and
        q√5 is larger, which squaring them tells exactly."""
        p, q = 2 * self.a + self.b, self.b
        if p >= 0 and q >= 0:
            return int(p > 0 or q > 0)
        if p <= 0 and q <= 0:
            return -1
        larger = p if p * p > 5 * q * q else q
        return 1 if larger > 0 else -1

    @exact_operand
    def __eq__(self, other: Golden) -> bool:
        return self.a == other.a and self.b == other.b

    @exact_operand
    def __lt__(self, other: Golden) -> bool:
        return (self - other).sign() < 0

    def __hash__(self) -> int:
        # Equal numbers need equal hashes, and Golden(2) == 2.
        return hash(self.a) if self.b == 0 else hash((self.a, self.b))

    def __bool__(self) -> bool:
        return bool(self.a or self.b)

    def __float__(self) -> float:
        return float(self.a) + float(self.b) * PHI_FLOAT

    def __str__(self) -> str:
        if self.b == 0:
            return str(self.a)
        # φ/2 rather than 1/2φ, which could be read as 1/(2φ).
        b = abs(self.b)
        phi = f'{"" if b.numerator == 1 else b.numerator}φ{"" if b.denominator == 1 else f"/{b.denominator}"}'
        if self.a == 0:
            return phi if self.b > 0 else f'-{phi}'
        return f'{self.a} {"+" if self.b > 0 else "-"} {phi}'

    def __repr__(self) -> str:
        return f'Golden({self})'


PHI_FLOAT = (1 + sqrt(5)) / 2
PHI = Golden(0, 1)
