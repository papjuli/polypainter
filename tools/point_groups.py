"""The polyhedral symmetry groups, worked out exactly.

src/groups.js and src/symmetry.js find these groups with floating point
numbers, telling matrices apart by rounding their entries. Here every entry is
a Golden number, a + bφ with fractions a and b, so a matrix can go into a set
or a dict as it is, and two matrices are the same exactly when they are equal.
tools/check_groups.py checks the app's groups against these.

Each named group is generated here by a few of its elements, the set of all
their products, which is a different description from the one the app uses:
it picks the groups' elements out of the octahedral and icosahedral groups by
their properties. The checker shows that the two agree.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Callable, NamedTuple, Sequence, TypeVar

from golden import PHI, Golden

T = TypeVar('T')
# Three of something: a vector's entries, or a matrix's rows. A tuple of a
# fixed length, unlike a Sequence, so a type checker knows there are three.
Triple = tuple[T, T, T]
Vector = Triple[Golden]
Matrix = Triple[Vector]


def triple(entry: Callable[[int], T]) -> Triple[T]:
    """The triple of entry(0), entry(1) and entry(2). A tuple comprehension
    would do the same, but a type checker can't tell how long it is."""
    return (entry(0), entry(1), entry(2))


def matrix(rows: Triple[Triple[int | Golden]]) -> Matrix:
    return triple(lambda i: triple(lambda j: Golden(0) + rows[i][j]))


def dot(u: Triple[Golden], v: Triple[int | Golden]) -> Golden:
    return u[0] * v[0] + u[1] * v[1] + u[2] * v[2]


def transpose(m: Matrix) -> Matrix:
    return triple(lambda i: triple(lambda j: m[j][i]))


def multiply(m: Matrix, n: Matrix) -> Matrix:
    """The matrix doing n, then m."""
    columns = transpose(n)
    return triple(lambda i: triple(lambda j: dot(m[i], columns[j])))


def apply(m: Matrix, v: Triple[int | Golden]) -> Vector:
    return triple(lambda i: dot(m[i], v))


def determinant(m: Matrix) -> Golden:
    (a, b, c), (d, e, f), (g, h, i) = m
    return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)


def trace(m: Matrix) -> Golden:
    return m[0][0] + m[1][1] + m[2][2]


def power(m: Matrix, exponent: int) -> Matrix:
    result = IDENTITY
    for _ in range(exponent):
        result = multiply(m, result)
    return result


# Exact determinants are slow, and the checker asks about the same few hundred
# matrices again and again.
@lru_cache(maxsize=None)
def is_rotation(m: Matrix) -> bool:
    return determinant(m) == 1


IDENTITY = matrix(((1, 0, 0), (0, 1, 0), (0, 0, 1)))
# A third of a turn about (1, 1, 1), which permutes the axes cyclically.
CYCLE = matrix(((0, 0, 1), (1, 0, 0), (0, 1, 0)))
# The mirror in the plane x = 0.
MIRROR = matrix(((-1, 0, 0), (0, 1, 0), (0, 0, 1)))
# The mirror in the plane x = y, which swaps the x and y axes.
SWAP = matrix(((0, 1, 0), (1, 0, 0), (0, 0, 1)))
# Half and quarter turns about the x axis.
HALF_TURN = matrix(((1, 0, 0), (0, -1, 0), (0, 0, -1)))
QUARTER_TURN = matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))


def fifth_turn() -> Matrix:
    """A fifth of a turn about the icosahedron's vertex v = (0, 1, φ), by
    Rodrigues' formula: cos θ I + sin θ [k]× + (1 - cos θ) k kᵀ, where k is v
    made a unit vector and [k]× is the matrix taking a vector u to k × u.

    For θ = 72°, cos θ = (φ - 1) / 2. Its sine involves √(φ + 2), which is not
    a Golden number, but neither is the length of v, which is √(φ + 2) as
    well, so sin θ k comes out as v / 2. In the last term the square of the
    length divides, which is fine."""
    v = (Golden(0), Golden(1), PHI)
    cos = (PHI - 1) / 2
    x, y, z = (component / 2 for component in v)
    cross = matrix(((0, -z, y), (z, 0, -x), (-y, x, 0)))
    along = (1 - cos) / dot(v, v)
    return triple(lambda i: triple(lambda j: cos * (i == j) + cross[i][j] + along * v[i] * v[j]))


FIFTH_TURN = fifth_turn()


def generate(generators: Sequence[Matrix]) -> list[Matrix]:
    """The group the given matrices generate, as all of its elements: the
    identity, and every product of generators, found by multiplying every
    element found so far by every generator until nothing new turns up."""
    elements = [IDENTITY]
    seen = {IDENTITY}
    # Iterating the list also visits the elements appended to it on the way.
    for element in elements:
        for generator in generators:
            product = multiply(generator, element)
            if product not in seen:
                seen.add(product)
                elements.append(product)
    return elements


class NamedGroup(NamedTuple):
    id: str
    name: str
    generators: list[Matrix]
    elements: list[Matrix]


def named(id: str, name: str, generators: list[Matrix]) -> NamedGroup:
    return NamedGroup(id, name, generators, generate(generators))


# The polyhedral point groups in Schoenflies notation, in the order
# src/symmetry.js lists them.
NAMED_GROUPS = [
    named('C1', 'None', []),
    named('T', 'Chiral tetrahedral', [CYCLE, HALF_TURN]),
    named('Td', 'Full tetrahedral', [CYCLE, HALF_TURN, SWAP]),
    named('Th', 'Pyritohedral', [CYCLE, MIRROR]),
    named('O', 'Chiral octahedral', [CYCLE, QUARTER_TURN]),
    named('Oh', 'Full octahedral', [CYCLE, QUARTER_TURN, MIRROR]),
    named('I', 'Chiral icosahedral', [CYCLE, FIFTH_TURN]),
    named('Ih', 'Full icosahedral', [CYCLE, FIFTH_TURN, MIRROR]),
]
GROUPS = {group.id: group for group in NAMED_GROUPS}

# The kinds of rotation by their traces, 1 + 2 cos θ for a turn by θ.
ROTATIONS = {
    Golden(3): ('identity', 'identity'),
    Golden(-1): ('half turn', 'half turns'),
    Golden(0): ('third turn', 'third turns'),
    Golden(1): ('quarter turn', 'quarter turns'),
    PHI: ('fifth turn', 'fifth turns'),
    1 - PHI: ('two-fifths turn', 'two-fifths turns'),
}


@lru_cache(maxsize=None)
def kind(m: Matrix, count: int = 1) -> str:
    """What a symmetry does, in words, as one or as `count` of them. A
    reflection is a rotation followed by the point reflection through the
    center, which is a mirror when the rotation is a half turn."""
    if is_rotation(m):
        singular, plural = ROTATIONS[trace(m)]
    else:
        # The rotation is -m, whose trace is -trace(m).
        singular, plural = {
            Golden(3): ('point reflection', 'point reflections'),
            Golden(-1): ('mirror', 'mirrors'),
        }.get(-trace(m), ('rotary reflection', 'rotary reflections'))
    return singular if count == 1 else plural


def conjugacy_classes(group: Sequence[Matrix]) -> list[set[Matrix]]:
    """The group's elements sorted into the sets of those that are the same
    symmetry seen from a different place, g m g⁻¹ for some g in the group.
    The inverse of a rotation or reflection is its transpose."""
    classes = []
    placed: set[Matrix] = set()
    for m in group:
        if m not in placed:
            conjugates = {multiply(multiply(g, m), transpose(g)) for g in group}
            placed |= conjugates
            classes.append(conjugates)
    return classes
