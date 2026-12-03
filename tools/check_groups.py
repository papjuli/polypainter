"""Checks the app's symmetry groups against exact ones.

    .venv/bin/python tools/check_groups.py

src/groups.js and src/symmetry.js find the symmetry groups with floating point
numbers, telling matrices apart by rounding them. tools/point_groups.py works
them out exactly, each from a few generators. This prints the exact groups,
with their elements sorted into conjugacy classes, and checks that:

- each exact group has the order its name says, is made of rotations and
  reflections, and takes the solid it is named after to itself;
- the ways src/groups.js and src/symmetry.js pick each group's elements out of
  the octahedral and icosahedral groups give the same elements as its
  generators here;
- the app's octahedral, icosahedral and tetrahedral matrices are the exact
  ones, rounded;
- each solid offers exactly the named groups that take its vertices to its
  vertices, each with the exact group's elements;
- each symmetry's face maps take every face onto a face, its corners onto
  that face's corners, mirrored just when the symmetry is a reflection, and
  doing one symmetry after another maps the faces as their product does;
- each of the kaleidocycles' groups, whose symmetries only have face maps, is
  closed: doing two of its symmetries one after the other is one of them too.

It needs Node, which it runs to read the groups from the app.
"""

from __future__ import annotations

import json
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Sequence

from golden import PHI, Golden
from point_groups import (
    FIFTH_TURN,
    GROUPS,
    IDENTITY,
    NAMED_GROUPS,
    Matrix,
    Triple,
    apply,
    conjugacy_classes,
    is_rotation,
    kind,
    multiply,
    power,
    transpose,
    triple,
)

ROOT = Path(__file__).resolve().parent.parent
# How far apart the app's floating point numbers may be and still count as
# the same, as in src/symmetry.js.
EPSILON = 1e-6

ORDERS = {'C1': 1, 'T': 12, 'Td': 24, 'Th': 24, 'O': 24, 'Oh': 48, 'I': 60, 'Ih': 120}

# The vertices of the Platonic solids the groups belong to, placed as in
# src/polyhedra.js, and the solids each group takes to themselves. The
# pyritohedral symmetries are the ones the octahedron and icosahedron share.
TETRAHEDRON = [(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)]
OCTAHEDRON = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
# (0, ±1, ±φ) and its cyclic permutations.
ICOSAHEDRON = [
    point
    for y in (1, -1)
    for z in (PHI, -PHI)
    for point in [(0, y, z), (z, 0, y), (y, z, 0)]
]
KEPT = {
    'T': [TETRAHEDRON],
    'Td': [TETRAHEDRON],
    'Th': [OCTAHEDRON, ICOSAHEDRON],
    'O': [OCTAHEDRON],
    'Oh': [OCTAHEDRON],
    'I': [ICOSAHEDRON],
    'Ih': [ICOSAHEDRON],
}

# The order in which to list conjugacy classes, by what their elements do.
KIND_ORDER = [
    'identity',
    'half turn',
    'third turn',
    'quarter turn',
    'fifth turn',
    'two-fifths turn',
    'point reflection',
    'mirror',
    'rotary reflection',
]

failures: list[str] = []


def check(ok: bool, message: str) -> None:
    if not ok:
        failures.append(message)


def keeps(group: Sequence[Matrix], points: Sequence[Triple[int | Golden]]) -> bool:
    """Whether the group takes the points to themselves. Golden numbers equal
    the ints they are, so exact points can be looked up among int ones."""
    targets = set(points)
    return all(apply(m, point) in targets for m in group for point in points)


def check_exact_groups() -> None:
    # 5 is prime, so a matrix whose fifth power is the identity, and which
    # is not the identity itself, has order 5.
    check(power(FIFTH_TURN, 5) == IDENTITY and FIFTH_TURN != IDENTITY, 'the fifth turn does not have order 5')
    check(apply(FIFTH_TURN, (0, 1, PHI)) == (0, 1, PHI), 'the fifth turn moves its axis')

    for group in NAMED_GROUPS:
        check(len(group.elements) == ORDERS[group.id], f'{group.id} has order {len(group.elements)}')
        check(
            all(multiply(m, transpose(m)) == IDENTITY for m in group.elements),
            f'{group.id} has an element that is not a rotation or a reflection',
        )
        for solid in KEPT.get(group.id, []):
            check(keeps(group.elements, solid), f'{group.id} moves a solid it should keep')

    # How src/groups.js and src/symmetry.js pick out each group's elements.
    octahedral = set(GROUPS['Oh'].elements)
    icosahedral = set(GROUPS['Ih'].elements)

    def sign_of_product(m: Matrix) -> int:
        product = Golden(1)
        for entry in (entry for row in m for entry in row if entry):
            product *= entry
        return product.sign()

    tetrahedral = {m for m in octahedral if sign_of_product(m) > 0}
    picked = {
        'C1': {IDENTITY},
        'T': {m for m in tetrahedral if is_rotation(m)},
        'Td': tetrahedral,
        'Th': octahedral & icosahedral,
        'O': {m for m in octahedral if is_rotation(m)},
        'Oh': octahedral,
        'I': {m for m in icosahedral if is_rotation(m)},
        'Ih': icosahedral,
    }
    for group in NAMED_GROUPS:
        check(set(group.elements) == picked[group.id], f'{group.id} differs from the elements the app picks for it')


def describe_exact_groups() -> str:
    lines = ['The exact groups, with their elements sorted into conjugacy classes:']
    for group in NAMED_GROUPS:
        classes = sorted(
            conjugacy_classes(group.elements),
            key=lambda conjugates: (KIND_ORDER.index(kind(next(iter(conjugates)))), len(conjugates)),
        )
        terms = [f'{len(c)} {kind(next(iter(c)), len(c))}' for c in classes]
        line = f'  {group.id:3} {group.name:19} {len(group.elements):3} = {terms[0]}'
        indent = ' ' * line.index('=')
        # Lines break only between terms.
        for term in terms[1:]:
            if len(line) + len(term) + 3 > 100:
                lines.append(line)
                line = f'{indent}+ {term}'
            else:
                line += f' + {term}'
        lines.append(line)
    return '\n'.join(lines)


FloatMatrix = Triple[Triple[float]]
# A face's image, and the 2x2 matrix taking its face coordinates there.
FaceMap = tuple[int, float, float, float, float]


def load_app_groups() -> dict[str, Any]:
    """Reads the groups from src/groups.js and src/symmetry.js. JSON arrays
    come as lists, so the matrices and face maps become tuples, as their types
    here say."""
    output = subprocess.run(
        ['node', str(ROOT / 'tools' / 'groups.mjs')], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout
    app = json.loads(output)
    for name in ('octahedral', 'icosahedral', 'tetrahedral'):
        app[name] = [float_matrix(rows) for rows in app[name]]
    for solid in app['solids']:
        for element in solid['elements']:
            if element['matrix']:
                element['matrix'] = float_matrix(element['matrix'])
            element['faceMaps'] = [tuple(face_map) for face_map in element['faceMaps']]
    return app


def float_matrix(rows: list[list[float]]) -> FloatMatrix:
    return triple(lambda i: triple(lambda j: rows[i][j]))


def as_floats(m: Matrix) -> FloatMatrix:
    return triple(lambda i: triple(lambda j: float(m[i][j])))


def rounded(m: FloatMatrix) -> tuple[int, ...]:
    """A key for finding the exact matrix near a floating point one. Every
    entry of the exact matrices is 0, ±1/2, ±1, ±φ/2 or ±(φ - 1)/2, all far
    from where rounding to four places could go either way."""
    return tuple(round(entry * 10_000) for row in m for entry in row)


def close(a: Sequence[float], b: Sequence[float]) -> bool:
    return all(abs(x - y) < EPSILON for x, y in zip(a, b))


@lru_cache(maxsize=None)
def exact_elements(group_id: str) -> dict[tuple[int, ...], tuple[Matrix, FloatMatrix]]:
    return {rounded(as_floats(m)): (m, as_floats(m)) for m in GROUPS[group_id].elements}


def exact_element(m: FloatMatrix, group_id: str) -> Matrix | None:
    """The element of the exact group that the app's matrix is, rounded, if
    there is one."""
    found = exact_elements(group_id).get(rounded(m))
    if found and all(close(row, exact_row) for row, exact_row in zip(m, found[1])):
        return found[0]
    return None


def same_elements(matrices: Sequence[FloatMatrix], group_id: str) -> bool:
    """Whether the app's matrices are the exact group's elements, rounded."""
    found = [exact_element(m, group_id) for m in matrices]
    return None not in found and len(set(found)) == len(found) == len(GROUPS[group_id].elements)


@lru_cache(maxsize=None)
def generator_products(group_id: str) -> dict[tuple[int, Matrix], Matrix]:
    """Each generator of the group times each element, by the generator's
    index and the element."""
    group = GROUPS[group_id]
    return {(i, h): multiply(s, h) for i, s in enumerate(group.generators) for h in group.elements}


def compose(outer: Sequence[FaceMap], inner: Sequence[FaceMap]) -> list[FaceMap]:
    """The face maps of doing `inner`, then `outer`, as in src/symmetry.js."""
    result = []
    for face, xx, xy, yx, yy in inner:
        next_face, XX, XY, YX, YY = outer[face]
        result.append((next_face, XX * xx + XY * yx, XX * xy + XY * yy, YX * xx + YY * yx, YX * xy + YY * yy))
    return result


def identity_maps(face_count: int) -> list[FaceMap]:
    return [(f, 1, 0, 0, 1) for f in range(face_count)]


def same_maps(a: Sequence[FaceMap], b: Sequence[FaceMap]) -> bool:
    return all(f[0] == g[0] and close(f[1:], g[1:]) for f, g in zip(a, b))


def mirrors(face_map: FaceMap) -> bool:
    _, xx, xy, yx, yy = face_map
    return xx * yy - xy * yx < 0


def check_face_maps(solid_id: str, label: str, maps: Sequence[FaceMap], corners: list, reflection: bool) -> None:
    """That a symmetry's face maps take each face onto a face, its corners onto
    that face's corners, turning or mirroring it as a whole."""
    check(sorted(face for face, *_ in maps) == list(range(len(corners))), f'{solid_id} {label}: faces are not permuted')
    for f, face_map in enumerate(maps):
        g, xx, xy, yx, yy = face_map
        orthogonal = close([xx * xx + yx * yx, xy * xy + yy * yy, xx * xy + yx * yy], [1, 1, 0])
        check(orthogonal, f'{solid_id} {label}: the map of face {f} stretches it')
        check(mirrors(face_map) == reflection, f'{solid_id} {label}: the map of face {f} mirrors it wrongly')
        images = [(xx * x + xy * y, yx * x + yy * y) for x, y in corners[f]]
        fits = len(corners[f]) == len(corners[g]) and all(
            any(close(image, corner) for corner in corners[g]) for image in images
        )
        check(fits, f'{solid_id} {label}: face {f} does not fit onto face {g}')


def check_solid(solid: dict[str, Any]) -> None:
    solid_id, vertices, corners, elements = solid['id'], solid['vertices'], solid['corners'], solid['elements']

    # A group takes the vertices to themselves exactly when its generators
    # do, as every element is a product of generators.
    def keeps_vertices(generator: Matrix) -> bool:
        m = as_floats(generator)
        images = ([sum(m[i][k] * vertex[k] for k in range(3)) for i in range(3)] for vertex in vertices)
        return all(any(close(image, vertex) for vertex in vertices) for image in images)

    has = [group.id for group in NAMED_GROUPS if all(keeps_vertices(s) for s in group.generators)]
    offered = [group['id'] for group in solid['groups']]
    check(offered == has, f'{solid_id} offers {offered}, but its vertices have {has}')

    for group in solid['groups']:
        if group['id'] not in GROUPS:
            continue
        exact = GROUPS[group['id']]
        matrices = [elements[i]['matrix'] for i in group['elements']]
        check(
            group['order'] == len(exact.elements) and same_elements(matrices, exact.id),
            f'{solid_id} {exact.id}: the elements are not the exact ones',
        )
        reflections = not all(is_rotation(m) for m in exact.elements)
        check(group['reflections'] == reflections, f'{solid_id} {exact.id}: reflections marked wrongly')

    # The largest group the solid offers has all of its symmetries.
    largest = solid['groups'][-1]['id']
    if largest not in GROUPS:
        return
    maps_of: dict[Matrix, Sequence[FaceMap]] = {}
    for element in elements:
        m = exact_element(element['matrix'], largest)
        check(m is not None, f'{solid_id}: a symmetry is not in {largest}')
        if m is None:
            return
        maps_of[m] = element['faceMaps']
        check_face_maps(solid_id, kind(m), element['faceMaps'], corners, not is_rotation(m))

    # The face maps of a product are those of one symmetry after the other.
    # As before, checking products with the generators covers them all.
    check(same_maps(maps_of[IDENTITY], identity_maps(len(corners))), f'{solid_id}: the identity moves faces')
    for (i, h), product in generator_products(largest).items():
        generator = GROUPS[largest].generators[i]
        check(
            same_maps(maps_of[product], compose(maps_of[generator], maps_of[h])),
            f'{solid_id}: the face maps of a {kind(product)} are not those of its factors',
        )


def check_kaleidocycle(solid: dict[str, Any]) -> None:
    solid_id, corners, elements = solid['id'], solid['corners'], solid['elements']
    for group in solid['groups']:
        members = [elements[i]['faceMaps'] for i in group['elements']]
        check(len(members) == group['order'], f'{solid_id} {group["id"]}: the order is wrong')
        check(
            group['reflections'] == any(mirrors(maps[0]) for maps in members),
            f'{solid_id} {group["id"]}: reflections marked wrongly',
        )
        for maps in members:
            check_face_maps(solid_id, group['id'], maps, corners, mirrors(maps[0]))

        # The symmetries with each permutation of the faces, to look a
        # product up among. Any rounding of their floating point maps into a
        # key could go either way for some of them.
        by_faces: dict[tuple[int, ...], list[Sequence[FaceMap]]] = {}
        for maps in members:
            by_faces.setdefault(tuple(face for face, *_ in maps), []).append(maps)

        def has(maps: Sequence[FaceMap]) -> bool:
            return any(same_maps(maps, other) for other in by_faces.get(tuple(face for face, *_ in maps), []))

        twice = any(same_maps(a, b) for same in by_faces.values() for j, a in enumerate(same) for b in same[j + 1:])
        check(not twice, f'{solid_id} {group["id"]}: a symmetry is listed twice')
        check(has(identity_maps(len(corners))), f'{solid_id} {group["id"]}: the identity is missing')
        check(all(has(compose(g, h)) for g in members for h in members), f'{solid_id} {group["id"]}: not closed')


def main() -> None:
    check_exact_groups()
    print(describe_exact_groups())

    app = load_app_groups()
    for name, group_id in [('octahedral', 'Oh'), ('icosahedral', 'Ih'), ('tetrahedral', 'Td')]:
        check(same_elements(app[name], group_id), f'the app\'s {name} matrices are not the exact {group_id}')
    solids = [solid for solid in app['solids'] if not solid['kaleidocycle']]
    kaleidocycles = [solid for solid in app['solids'] if solid['kaleidocycle']]
    for solid in solids:
        check_solid(solid)
    for solid in kaleidocycles:
        check_kaleidocycle(solid)

    if failures:
        print(f'\n{len(failures)} check{"s" * (len(failures) != 1)} failed:', file=sys.stderr)
        for message in failures[:20]:
            print(f'  {message}', file=sys.stderr)
        if len(failures) > 20:
            print(f'  and {len(failures) - 20} more', file=sys.stderr)
        sys.exit(1)
    print(
        f'\nGroups OK: the app\'s octahedral, icosahedral and tetrahedral matrices are the exact ones, '
        f'its {len(solids)} solids offer the groups their vertices have, with the exact elements, and its '
        f'{len(kaleidocycles)} kaleidocycles\' groups are closed. Every symmetry fits faces onto faces, and maps '
        'them as its factors do.'
    )


if __name__ == '__main__':
    main()
