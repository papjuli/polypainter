// Prints the app's symmetry groups as JSON for tools/check_groups.py, which
// checks them against exact ones: the octahedral, icosahedral and tetrahedral
// matrices of src/groups.js, and for each solid its vertices, each face's
// corners in face coordinates, and the groups src/symmetry.js offers on it.
// A solid's groups share one list of elements and give theirs as indices into
// it. Matrices are written as their rows.
import { ICOSAHEDRAL, OCTAHEDRAL, TETRAHEDRAL } from '../src/groups.js';
import { POLYHEDRA, toFaceCoordinates } from '../src/polyhedra.js';
import { symmetryGroups } from '../src/symmetry.js';

// three.js keeps a matrix's entries column by column.
const rows = ({ elements: e }) => [
  [e[0], e[3], e[6]],
  [e[1], e[4], e[7]],
  [e[2], e[5], e[8]],
];

const solids = [...POLYHEDRA.values()].map((polyhedron) => {
  const { id, vertices, faces, faceFrames, ring } = polyhedron;
  const groups = symmetryGroups(polyhedron);
  const elements = [...new Set(groups.flatMap((group) => group.elements))];
  const index = new Map(elements.map((element, i) => [element, i]));
  return {
    id,
    kaleidocycle: Boolean(ring),
    vertices: vertices.map((vertex) => vertex.toArray()),
    corners: faces.map((face, f) => face.map((i) => toFaceCoordinates(faceFrames[f], vertices[i]))),
    // Kaleidocycles' symmetries may have face maps only.
    elements: elements.map(({ matrix, faceMaps }) => ({
      matrix: matrix ? rows(matrix) : null,
      faceMaps: faceMaps.map(({ face, xx, xy, yx, yy }) => [face, xx, xy, yx, yy]),
    })),
    groups: groups.map((group) => ({
      id: group.id,
      order: group.order,
      reflections: group.reflections,
      elements: group.elements.map((element) => index.get(element)),
    })),
  };
});

process.stdout.write(
  JSON.stringify({
    octahedral: OCTAHEDRAL.map(rows),
    icosahedral: ICOSAHEDRAL.map(rows),
    tetrahedral: TETRAHEDRAL.map(rows),
    solids,
  }),
);
