import * as THREE from 'three';
import { SHAPES } from './shapes.js';

// A painting saved as a file, to open in the app again. The history is the
// painting, so the file holds the actions since the last clear, which draw it
// again just as it was and can still be undone one by one once it is opened.
// The actions before the clear and the redo stack are left out.
//
// The file is JSON. It names the solid, its symmetry groups and the stamps'
// shapes by id, and the faces by index, so it opens only as long as those
// stay the same. Fills are kept as the atlas pixels they covered, so a
// painting with fills also needs an atlas of the same size, which is only
// smaller on a device that can't hold one as large.
//
// The long lists of numbers, a stroke's points and a fill's pixels, are
// packed as their bytes, little-endian, compressed with deflate and written
// in base64. A fill's pixel indices go up, so they are packed as the steps
// from each to the next, which are small and compress well. That keeps the
// numbers exact and the file small: a fill, whose bytes alone can take a
// megabyte, packs into about a tenth of that.

const FORMAT = 'polypainter-painting';
const VERSION = 1;

const NOT_A_PAINTING = "It isn't a painting saved from PolyPainter.";
const DAMAGED = 'The file is damaged.';

// An error whose message is meant for the user.
class PaintingFileError extends Error {}

function check(condition) {
  if (!condition) throw new PaintingFileError(DAMAGED);
}

// The painting as the text of a file.
export async function paintingFile({ polyhedron, layout, group, turn, history }) {
  const sinceClear = history.slice(history.findLastIndex((action) => action.type === 'clear') + 1);
  return JSON.stringify({
    format: FORMAT,
    version: VERSION,
    solid: polyhedron.id,
    group: group.id,
    turn,
    atlas: [layout.width, layout.height],
    history: await Promise.all(sinceClear.map(saveAction)),
  });
}

async function saveAction(action) {
  const color = saveColor(action.color);
  if (action.type === 'stroke') {
    const { type, group, radius, turn, points, faces, radii } = action;
    return {
      type,
      group: group.id,
      color,
      radius,
      turn,
      points: await pack(Float64Array.from(points.flatMap((point) => point.toArray()))),
      faces: await pack(Uint16Array.from(faces)),
      radii: await pack(Float64Array.from(radii)),
    };
  }
  if (action.type === 'stamp') {
    const { type, group, shape, radius, angle, turn, point, face } = action;
    return { type, group: group.id, color, shape, radius, angle, turn, point: point.toArray(), face };
  }
  const { type, runs, rim } = action;
  return {
    type,
    color,
    runs: await pack(steps(runs)),
    rim: { pixels: await pack(steps(rim.pixels)), colors: await pack(rim.colors) },
  };
}

// The painting saved in a file's text, as { painting, group, turn, history }:
// which of `paintings` it is of, the symmetry group and turn it had, and its
// history, with actions as the painter records them. Throws an error to show
// the user if the text isn't a painting that can be opened.
export async function readPaintingFile(text, paintings) {
  let file = null;
  try {
    file = JSON.parse(text);
  } catch {
    // Not JSON at all.
  }
  if (file?.format !== FORMAT) throw new PaintingFileError(NOT_A_PAINTING);
  check(Number.isInteger(file.version) && file.version >= 1);
  if (file.version > VERSION) {
    throw new PaintingFileError('It was saved by a newer version of PolyPainter. Reload the page to update it.');
  }
  const painting = [...paintings].find(({ polyhedron }) => polyhedron.id === file.solid);
  if (!painting) throw new PaintingFileError("It is a painting of a solid that PolyPainter doesn't have.");

  try {
    check(Array.isArray(file.history));
    const { layout } = painting;
    if (file.history.some((action) => action?.type === 'bucket')) {
      check(Array.isArray(file.atlas));
      if (file.atlas[0] !== layout.width || file.atlas[1] !== layout.height) {
        throw new PaintingFileError('Its fills were saved for a texture of another size than this device uses.');
      }
    }
    return {
      painting,
      group: readGroup(painting, file.group),
      turn: readTurn(file.turn),
      history: await Promise.all(file.history.map((action) => readAction(painting, action))),
    };
  } catch (error) {
    // Whatever else is wrong with the file, as a part of it that is missing
    // or of the wrong kind, it is damaged.
    if (error instanceof PaintingFileError) throw error;
    throw new PaintingFileError(DAMAGED, { cause: error });
  }
}

async function readAction(painting, action) {
  const { type } = action;
  const color = readColor(action.color);
  if (type === 'stroke') {
    const coordinates = await unpack(Float64Array, action.points);
    const faces = Array.from(await unpack(Uint16Array, action.faces));
    const radii = Array.from(await unpack(Float64Array, action.radii));
    check(faces.length > 0 && coordinates.length === 3 * faces.length && radii.length === faces.length);
    check(coordinates.every(Number.isFinite));
    faces.forEach((face) => readFace(painting, face));
    radii.forEach(readRadius);
    return {
      type,
      group: readGroup(painting, action.group),
      color,
      radius: readRadius(action.radius),
      turn: readTurn(action.turn),
      points: faces.map((_, k) => new THREE.Vector3().fromArray(coordinates, 3 * k)),
      faces,
      radii,
    };
  }
  if (type === 'stamp') {
    const { shape, angle, point } = action;
    check(SHAPES.some(({ id }) => id === shape));
    check(Number.isFinite(angle));
    check(Array.isArray(point) && point.length === 3 && point.every(Number.isFinite));
    return {
      type,
      group: readGroup(painting, action.group),
      color,
      shape,
      radius: readRadius(action.radius),
      angle,
      turn: readTurn(action.turn),
      point: new THREE.Vector3().fromArray(point),
      face: readFace(painting, action.face),
    };
  }
  check(type === 'bucket');
  const size = painting.layout.width * painting.layout.height;
  const runs = sums(await unpack(Uint32Array, action.runs));
  const pixels = sums(await unpack(Uint32Array, action.rim.pixels));
  const colors = await unpack(Float32Array, action.rim.colors);
  check(runs.length % 2 === 0 && runs.every((i) => i <= size));
  check(pixels.every((i) => i < size) && colors.length === 4 * pixels.length && colors.every(Number.isFinite));
  return { type, color, runs, rim: { pixels, colors } };
}

function readGroup({ groups }, id) {
  const group = groups.find((other) => other.id === id);
  check(group);
  return group;
}

function readTurn(turn) {
  check(Number.isFinite(turn) && turn >= 0 && turn <= 1);
  return turn;
}

function readFace({ polyhedron }, face) {
  check(Number.isInteger(face) && face >= 0 && face < polyhedron.faces.length);
  return face;
}

function readRadius(radius) {
  check(Number.isFinite(radius) && radius > 0);
  return radius;
}

// Colors are saved as sRGB hex, like '#b23a2e', or null for transparent
// paint. The app's colors all start out as hex colors, from the swatches, the
// color picker or the Pick tool, and turned back into one they come out the
// same, so each is opened again exactly as it was.
const saveColor = (color) => (color === null ? null : `#${color.getHexString()}`);

function readColor(hex) {
  if (hex === null) return null;
  check(typeof hex === 'string' && /^#[0-9a-f]{6}$/i.test(hex));
  return new THREE.Color(hex);
}

// The typed arrays that numbers are packed as, with the name in the DataView
// methods that write and read them little-endian, whatever the byte order of
// the machine.
const PACKED_TYPES = new Map([
  [Float64Array, 'Float64'],
  [Float32Array, 'Float32'],
  [Uint32Array, 'Uint32'],
  [Uint16Array, 'Uint16'],
]);

// btoa() takes the bytes as a string of characters, which String.fromCharCode()
// can only make from so many at once.
const CHUNK_SIZE = 0x8000;

// A typed array of numbers, packed as text.
async function pack(numbers) {
  const Type = numbers.constructor;
  const size = Type.BYTES_PER_ELEMENT;
  const view = new DataView(new ArrayBuffer(numbers.length * size));
  const set = `set${PACKED_TYPES.get(Type)}`;
  numbers.forEach((number, i) => view[set](i * size, number, true));
  const bytes = await transform(view, new CompressionStream('deflate'));
  let binary = '';
  for (let i = 0; i < bytes.length; i += CHUNK_SIZE) {
    binary += String.fromCharCode(...bytes.subarray(i, i + CHUNK_SIZE));
  }
  return btoa(binary);
}

// The typed array of numbers packed as text by pack().
async function unpack(Type, text) {
  check(typeof text === 'string');
  const packed = Uint8Array.from(atob(text), (character) => character.charCodeAt(0));
  const bytes = await transform(packed, new DecompressionStream('deflate'));
  const size = Type.BYTES_PER_ELEMENT;
  check(bytes.length % size === 0);
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  const get = `get${PACKED_TYPES.get(Type)}`;
  return Type.from({ length: bytes.length / size }, (_, i) => view[get](i * size, true));
}

async function transform(bytes, stream) {
  return new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(stream)).arrayBuffer());
}

// The steps from each of a list of pixel indices to the next, and back. They
// are worked out modulo 2³², as a Uint32Array does, so they give the indices
// back exactly whatever order they are in, though only indices in increasing
// order make small steps.
const steps = (indices) => Uint32Array.from(indices, (index, k) => index - (k > 0 ? indices[k - 1] : 0));

function sums(steps) {
  const indices = Uint32Array.from(steps);
  for (let k = 1; k < indices.length; k++) indices[k] += indices[k - 1];
  return indices;
}
