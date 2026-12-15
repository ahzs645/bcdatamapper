import assert from 'node:assert/strict'
import { test } from 'node:test'
import { clipToBox, ringArea } from './geometry.mjs'

const square = [[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]

test('a ring inside the box keeps its area', () => {
  assert.equal(Math.abs(ringArea(clipToBox(square, -1, -1, 3, 3))), 4)
})

test('a box cuts a ring to their overlap', () => {
  assert.equal(Math.abs(ringArea(clipToBox(square, 1, 1, 5, 5))), 1)
  assert.equal(clipToBox(square, 5, 5, 6, 6).length, 0)
})

test('a concave ring is clipped to its true overlap area', () => {
  // A U shape: 3 x 3 with the middle column's top two cells cut out (area 7).
  const u = [[0, 0], [3, 0], [3, 3], [2, 3], [2, 1], [1, 1], [1, 3], [0, 3]]
  assert.equal(Math.abs(ringArea(u)), 7)
  // The box over the top two rows holds the two arms only: 2 + 2.
  assert.equal(Math.abs(ringArea(clipToBox(u, 0, 1, 3, 3))), 4)
})

test('cells tiling a ring sum to its area', () => {
  const ring = [[0.1, 0.2], [2.7, 0.4], [2.2, 2.9], [0.9, 1.6], [0.3, 2.5]]
  let sum = 0
  for (let x = 0; x < 3; x++) for (let y = 0; y < 3; y++) sum += Math.abs(ringArea(clipToBox(ring, x, y, x + 1, y + 1)))
  assert.ok(Math.abs(sum - Math.abs(ringArea(ring))) < 1e-12)
})
