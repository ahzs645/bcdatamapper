// Planar ring helpers for the area-weighted climate tables. A ring is [[x, y], ...], open or closed.

/** Signed shoelace area (positive counter-clockwise), in squared input units. */
export function ringArea(ring) {
  let sum = 0
  for (let i = 0, n = ring.length; i < n; i++) {
    const [x0, y0] = ring[i]
    const [x1, y1] = ring[(i + 1) % n]
    sum += x0 * y1 - x1 * y0
  }
  return sum / 2
}

function clipEdge(ring, inside, cross) {
  const out = []
  for (let i = 0, n = ring.length; i < n; i++) {
    const a = ring[i]
    const b = ring[(i + 1) % n]
    const ina = inside(a)
    const inb = inside(b)
    if (ina) out.push(a)
    if (ina !== inb) out.push(cross(a, b))
  }
  return out
}

const at = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]

/**
 * Sutherland–Hodgman clip of one ring to an axis-aligned box. A concave ring may come back
 * with zero-width bridges along the box's edge; they add no area, which is all this is for.
 */
export function clipToBox(ring, x0, y0, x1, y1) {
  let r = ring.length > 1 && ring[0][0] === ring.at(-1)[0] && ring[0][1] === ring.at(-1)[1] ? ring.slice(0, -1) : ring
  r = clipEdge(r, (p) => p[0] >= x0, (a, b) => at(a, b, (x0 - a[0]) / (b[0] - a[0])))
  if (!r.length) return r
  r = clipEdge(r, (p) => p[0] <= x1, (a, b) => at(a, b, (x1 - a[0]) / (b[0] - a[0])))
  if (!r.length) return r
  r = clipEdge(r, (p) => p[1] >= y0, (a, b) => at(a, b, (y0 - a[1]) / (b[1] - a[1])))
  if (!r.length) return r
  return clipEdge(r, (p) => p[1] <= y1, (a, b) => at(a, b, (y1 - a[1]) / (b[1] - a[1])))
}
