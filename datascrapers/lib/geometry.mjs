/** How many positions a GeoJSON polygon or multipolygon holds, each ring's closing one included; 0 for anything else. */
export function countPositions(geometry) {
  const inRings = (rings) => rings.reduce((sum, ring) => sum + ring.length, 0)
  if (geometry?.type === 'Polygon') return inRings(geometry.coordinates)
  if (geometry?.type === 'MultiPolygon') return geometry.coordinates.reduce((sum, rings) => sum + inRings(rings), 0)
  return 0
}
