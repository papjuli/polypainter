import assert from 'node:assert/strict';
import { deflateSync, inflateSync } from 'node:zlib';
import { Color } from 'three';
import { BASE_COLOR, createAtlasLayout } from './painter.js';
import { paintingFile, readPaintingFile } from './paintingfile.js';
import { POLYHEDRA, atTurn } from './polyhedra.js';
import { SHAPES } from './shapes.js';
import { symmetryGroups } from './symmetry.js';

const paintings = [...POLYHEDRA.values()].map((polyhedron) => {
  const groups = symmetryGroups(polyhedron);
  return {
    polyhedron,
    layout: createAtlasLayout(polyhedron, 4096),
    groups,
    group: groups.find((group) => group.preferred),
    history: [],
    redoStack: [],
    turn: 0,
  };
});
const paintingOf = (id) => paintings.find(({ polyhedron }) => polyhedron.id === id);

// A stroke across the centers of the given faces, `steps` dabs to a face,
// shrinking toward its end like a tapered one.
function stroke(painting, faces, { group = painting.group, color = new Color('#b23a2e'), turn = 0, steps = 3 } = {}) {
  const { faceFrames } = atTurn(painting.polyhedron, turn);
  const action = { type: 'stroke', group, color, radius: 0.032, turn, points: [], faces: [], radii: [] };
  faces.forEach((face, k) => {
    for (let step = 0; step < steps; step++) {
      const { center, right } = faceFrames[face];
      action.points.push(center.clone().addScaledVector(right, step / steps / 10));
      action.faces.push(face);
      action.radii.push(0.032 * (1 - (k * steps + step) / (faces.length * steps)));
    }
  });
  return action;
}

function stamp(painting, face, { group = painting.group, color = null, turn = 0 } = {}) {
  const { center } = atTurn(painting.polyhedron, turn).faceFrames[face];
  return { type: 'stamp', group, color, shape: SHAPES.at(-1).id, radius: 0.064, angle: -2.5, turn, point: center.clone(), face };
}

function bucket(painting, color = new Color('#2a9d8f')) {
  const size = painting.layout.width * painting.layout.height;
  return {
    type: 'bucket',
    color,
    runs: Uint32Array.from([0, 10, 4000, 4321, size - 7, size]),
    rim: {
      pixels: Uint32Array.from([10, 3999, size - 8]),
      colors: Float32Array.from([0.1, 0.2, 0.3, 0.6, 0.01, 0.02, 0.03, 0.05, 0, 0, 0, 0]),
    },
  };
}

// Opens a painting's file and checks that it comes back as it was, from the
// last clear on.
async function checkRoundTrip(painting) {
  const name = painting.polyhedron.id;
  const text = await paintingFile(painting);
  const opened = await readPaintingFile(text, paintings);
  const { history } = painting;
  const sinceClear = history.slice(history.findLastIndex((action) => action.type === 'clear') + 1);
  assert.equal(opened.painting, painting, name);
  assert.equal(opened.group, painting.group, name);
  assert.equal(opened.turn, painting.turn, name);
  assert.deepEqual(opened.history, sinceClear, name);
  // The symmetry groups are the painting's own, not copies.
  opened.history.forEach((action, k) => assert.equal(action.group, sinceClear[k].group, name));
  // Saved again, it makes the same file.
  assert.equal(await paintingFile({ ...painting, history: opened.history }), text, name);
  return text;
}

// Every solid, with a stroke over all its faces in every group it offers, a
// stamp on its last face and a fill, all after a clear, whose action before
// it is left out. The stroke is erased with the base color, and the stamp
// cuts a hole with transparent paint.
for (const painting of paintings) {
  const { polyhedron, groups } = painting;
  const turn = polyhedron.ring ? 0.75 : 0;
  const lastFace = polyhedron.faces.length - 1;
  const everyFace = polyhedron.faces.map((_, f) => f);
  painting.turn = turn;
  painting.group = groups[0];
  painting.history = [
    stroke(painting, [0]),
    { type: 'clear' },
    ...groups.map((group) => stroke(painting, everyFace, { group, turn })),
    stroke(painting, [lastFace], { color: BASE_COLOR, turn }),
    stamp(painting, lastFace, { turn }),
    bucket(painting),
    bucket(painting, null),
  ];
  await checkRoundTrip(painting);
}

// A painting with nothing on it since the last clear opens as an empty
// history.
const cube = paintingOf('cube');
cube.history = [stroke(cube, [1]), { type: 'clear' }];
assert.equal((await readPaintingFile(await paintingFile(cube), paintings)).history.length, 0);

// A stroke long enough that its packed points take several chunks of base64.
cube.history = [stroke(cube, [0, 1, 2, 3, 4, 5], { steps: 2000 })];
const long = JSON.parse(await checkRoundTrip(cube));
assert.ok(long.history[0].points.length > 0x8000);

// The numbers are packed little-endian and deflated in the zlib format: face
// 258 is the bytes 2, 1. A fill's pixel indices are packed as the steps from
// each to the next, modulo 2³².
const unpacked = (text) => [...inflateSync(Buffer.from(text, 'base64'))];
cube.history = [{ ...stroke(cube, [0]), faces: [258] }, { ...bucket(cube), runs: Uint32Array.from([5, 1, 3, 9]) }];
const packed = JSON.parse(await paintingFile(cube)).history;
assert.deepEqual(unpacked(packed[0].faces), [2, 1]);
assert.deepEqual(unpacked(packed[1].runs), [5, 0, 0, 0, 252, 255, 255, 255, 2, 0, 0, 0, 6, 0, 0, 0]);
cube.history.shift();
assert.deepEqual((await readPaintingFile(await paintingFile(cube), paintings)).history[0].runs, cube.history[0].runs);

// Files that don't open, with the reason given.
cube.history = [stroke(cube, [0, 1]), stamp(cube, 2), bucket(cube)];
const saved = JSON.parse(await paintingFile(cube));
const pack = (Type, numbers) => deflateSync(new Uint8Array(Type.from(numbers).buffer)).toString('base64');
const edited = (change) => {
  const file = structuredClone(saved);
  change(file);
  return JSON.stringify(file);
};
const refuses = (text, reason, message) => assert.rejects(readPaintingFile(text, paintings), reason, message);

await refuses('', /isn't a painting/, 'empty file');
await refuses('{"format": "polypainter-painting"', /isn't a painting/, 'cut-off JSON');
await refuses('null', /isn't a painting/, 'JSON null');
await refuses(JSON.stringify({ solid: 'cube', history: [] }), /isn't a painting/, 'no format');
await refuses(edited((file) => { file.version = 2; }), /newer version/, 'newer version');
await refuses(edited((file) => { file.solid = 'teapot'; }), /doesn't have/, 'unknown solid');
await refuses(edited((file) => { file.atlas = [1024, 1024]; }), /another size/, 'other atlas size');

const DAMAGED = /damaged/;
await refuses(edited((file) => { delete file.version; }), DAMAGED, 'no version');
await refuses(edited((file) => { file.history = {}; }), DAMAGED, 'history not a list');
await refuses(edited((file) => { file.group = 'D4'; }), DAMAGED, 'unknown group');
await refuses(edited((file) => { file.turn = 2; }), DAMAGED, 'turn past 1');
await refuses(edited((file) => { file.history.push(null); }), DAMAGED, 'null action');
await refuses(edited((file) => { file.history.push({ type: 'clear' }); }), DAMAGED, 'clear action');
await refuses(edited((file) => { file.history[0].color = 'red'; }), DAMAGED, 'named color');
await refuses(edited((file) => { file.history[0].points = 'not base64!'; }), DAMAGED, 'bad base64');
await refuses(edited((file) => { file.history[0].points = file.history[0].points.slice(0, -4); }), DAMAGED, 'missing point');
await refuses(edited((file) => { file.history[0].faces = pack(Uint16Array, [0]); }), DAMAGED, 'face count');
await refuses(edited((file) => { file.history[0].faces = btoa('not deflated'); }), DAMAGED, 'not deflated');
await refuses(edited((file) => { file.history[0].radii = pack(Uint8Array, [1, 2, 3]); }), DAMAGED, 'part of a number');
await refuses(edited((file) => { file.history[1].face = 6; }), DAMAGED, 'face out of range');
await refuses(edited((file) => { file.history[1].shape = 'square'; }), DAMAGED, 'unknown shape');
await refuses(edited((file) => { file.history[1].radius = 0; }), DAMAGED, 'zero radius');
await refuses(edited((file) => { delete file.history[1].point; }), DAMAGED, 'no point');
await refuses(edited((file) => { delete file.history[2].rim; }), DAMAGED, 'no rim');
await refuses(edited((file) => { file.history[2].runs = pack(Uint32Array, [0, 1, 2]); }), DAMAGED, 'odd runs');
await refuses(edited((file) => { file.history[2].rim.pixels = pack(Uint32Array, [1, 2, 3, 4]); }), DAMAGED, 'rim colors missing');

// Without fills, the atlas size doesn't matter.
const withoutFill = edited((file) => {
  file.history.pop();
  file.atlas = [1024, 1024];
});
assert.equal((await readPaintingFile(withoutFill, paintings)).history.length, 2);

console.log(`Saved and opened paintings of ${paintings.length} solids.`);
