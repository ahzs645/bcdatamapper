#!/usr/bin/env node
// Area-weighted climate tables: every band of the pinned bc-climate-u6 release, averaged over
// each polygon of a boundary set by the share of the polygon each native grid cell covers.
//
//   node build.mjs                 # every boundary set in BOUNDARIES, from the cached tiles
//   node build.mjs --release <id>  # pin another release (default: the one in output/manifest.json,
//                                  # else latest.json at build time)
//
// Tiles are cached under datascrapers/climate/climatedata-ca/cache/ (ignored); the first run
// downloads about 110 MB. Output is committed: small JSON tables, no geometry.

import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { gunzipSync, gzipSync } from 'node:zlib'
import { clipToBox, ringArea } from './geometry.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const REPO = join(HERE, '../../../..')
const CACHE = join(HERE, '../cache/bc-climate-u6')
const OUT = join(HERE, 'output')
const ROOT_URL = 'https://data.map.ahmad.sh/climate/bc-climate-u6/'
// The snow grid (archived ClimateBC, 2M cells, 4 bands, no percentiles) is left out: its cells
// are 1/30 the size and it has no ensemble to draw a band from.
const GRID = 'u6'
const KM_PER_DEGREE = 111.32

/** Boundary sets to tabulate. `code` and `name` read a feature's properties. */
const BOUNDARIES = [
  {
    id: 'fsa',
    label: 'Forward sortation areas (2021)',
    boundarySetId: 'statcan-cfsa-2021-bc',
    file: 'datascrapers/bc/boundaries/output/StatCan/bc_fsa_2021.geojson.gz',
    code: (p) => p.CFSAUID,
    name: (p) => p.boundaryName ?? p.CFSAUID,
  },
]

const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex')
const gunzipMaybe = (bytes) => (bytes[0] === 0x1f && bytes[1] === 0x8b ? gunzipSync(bytes) : bytes)

async function cachedBytes(url, path, expectSha) {
  const file = join(CACHE, path)
  if (existsSync(file)) {
    const bytes = readFileSync(file)
    if (!expectSha || sha256(bytes) === expectSha) return bytes
  }
  const response = await fetch(url)
  if (!response.ok) throw new Error(`${response.status} ${url}`)
  const bytes = Buffer.from(await response.arrayBuffer())
  if (expectSha && sha256(bytes) !== expectSha) throw new Error(`checksum mismatch: ${url}`)
  mkdirSync(dirname(file), { recursive: true })
  writeFileSync(file, bytes)
  return bytes
}

async function releaseJson(base, path) {
  return JSON.parse(gunzipMaybe(await cachedBytes(new URL(path, base).href, path)).toString('utf8'))
}

/** Every present cell of the grid, with where its values sit in its tile. */
async function readGrid(base, grid) {
  const cells = new Map() // row * cols + col -> { tile, i }
  for (const tile of grid.tiles) {
    const { indices } = await releaseJson(base, tile.geometry)
    if (indices.length !== tile.count) throw new Error(`tile ${tile.id}: ${indices.length} cells, expected ${tile.count}`)
    indices.forEach((cell, i) => {
      const row = tile.row + Math.floor(cell / tile.width)
      const col = tile.col + (cell % tile.width)
      cells.set(row * (grid.xEdges.length - 1) + col, { tile: tile.id, i })
    })
  }
  if (cells.size !== grid.cellCount) throw new Error(`grid has ${cells.size} cells, manifest says ${grid.cellCount}`)
  return cells
}

/** The first edge index i with edges[i] <= value < edges[i+1], for ascending edges. */
function edgeIndex(edges, value) {
  let lo = 0
  let hi = edges.length - 2
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (edges[mid] <= value) lo = mid
    else hi = mid - 1
  }
  return lo
}

function polygonsOf(geometry) {
  if (geometry.type === 'Polygon') return [geometry.coordinates]
  if (geometry.type === 'MultiPolygon') return geometry.coordinates
  throw new Error(`unsupported geometry ${geometry.type}`)
}

/**
 * Each grid cell's share of a polygon, by area on the ground: the polygon is cut into the
 * grid's columns, then each strip into rows. Holes subtract. Cells absent from the grid are
 * kept too (key -1 collects their area) so coverage can be reported.
 */
function cellWeights(geometry, grid, cells) {
  const { xEdges, yEdges } = grid
  const cols = xEdges.length - 1
  const weights = new Map()
  let total = 0
  for (const polygon of polygonsOf(geometry)) {
    let west = Infinity, east = -Infinity, south = Infinity, north = -Infinity
    for (const [x, y] of polygon[0]) {
      west = Math.min(west, x); east = Math.max(east, x); south = Math.min(south, y); north = Math.max(north, y)
    }
    const c0 = edgeIndex(xEdges, west), c1 = edgeIndex(xEdges, east)
    const r0 = edgeIndex(yEdges, south), r1 = edgeIndex(yEdges, north)
    for (let col = c0; col <= c1; col++) {
      const x0 = xEdges[col], x1 = xEdges[col + 1]
      const strip = polygon.map((ring) => clipToBox(ring, x0, -90, x1, 90)).filter((ring) => ring.length >= 3)
      if (!strip.length) continue
      for (let row = r0; row <= r1; row++) {
        const y0 = yEdges[row], y1 = yEdges[row + 1]
        let area = 0
        strip.forEach((ring, k) => {
          const a = Math.abs(ringArea(clipToBox(ring, x0, y0, x1, y1)))
          area += k === 0 ? a : -a
        })
        if (area <= 0) continue
        const km2 = area * KM_PER_DEGREE ** 2 * Math.cos((((y0 + y1) / 2) * Math.PI) / 180)
        const key = row * cols + col
        const at = cells.has(key) ? key : -1
        weights.set(at, (weights.get(at) ?? 0) + km2)
        total += km2
      }
    }
  }
  return { weights, total }
}

const round = (value) => (value == null ? null : Number(value.toPrecision(5)))

async function main() {
  const args = process.argv.slice(2)
  const pinned = args.includes('--release')
    ? args[args.indexOf('--release') + 1]
    : existsSync(join(OUT, 'manifest.json'))
      ? JSON.parse(readFileSync(join(OUT, 'manifest.json'), 'utf8')).release
      : JSON.parse(gunzipMaybe(Buffer.from(await (await fetch(ROOT_URL + 'latest.json')).arrayBuffer())).toString()).release
  const base = new URL(`releases/${pinned}/`, ROOT_URL)
  const manifest = await releaseJson(base, 'manifest.json')
  if (manifest.format !== 'bcdatamapper-native-grid-v1' || manifest.release !== pinned) throw new Error('unexpected release manifest')
  const grid = await releaseJson(base, manifest.grids[GRID].path)
  const cells = await readGrid(base, grid)
  const products = []
  for (const item of manifest.products.filter((p) => p.grid === GRID)) {
    const product = await releaseJson(base, item.path)
    const tiles = new Map()
    for (const tile of product.tiles) {
      const bytes = gunzipMaybe(await cachedBytes(new URL(tile.path, base).href, tile.path, tile.sha256))
      tiles.set(tile.id, new Float64Array(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)))
    }
    products.push({ item, product, tiles })
    console.log(`read ${item.id}: ${product.bands.length} bands`)
  }
  const tileCounts = new Map(grid.tiles.map((t) => [t.id, t.count]))
  const value = (p, key, band) => {
    const at = cells.get(key)
    const count = tileCounts.get(at.tile)
    return p.tiles.get(at.tile)[band * count + at.i]
  }

  mkdirSync(OUT, { recursive: true })
  const files = {}
  for (const boundary of BOUNDARIES) {
    const raw = readFileSync(join(REPO, boundary.file))
    const collection = JSON.parse(gunzipMaybe(raw).toString('utf8'))
    const areas = []
    for (const feature of collection.features) {
      const { weights, total } = cellWeights(feature.geometry, grid, cells)
      const outside = weights.get(-1) ?? 0
      weights.delete(-1)
      const values = {}
      let covered = null
      for (const p of products) {
        values[p.item.id] = p.product.bands.map((_, band) => {
          let sum = 0, weight = 0
          for (const [key, w] of weights) {
            const v = value(p, key, band)
            if (Number.isFinite(v)) { sum += v * w; weight += w }
          }
          if (p.item.id === 'tg_mean' && band === 0) covered = total ? weight / total : 0
          return weight ? round(sum / weight) : null
        })
      }
      areas.push({
        code: boundary.code(feature.properties),
        name: boundary.name(feature.properties),
        areaKm2: Math.round(total),
        cells: weights.size,
        // Share of the polygon over grid cells with a value (the grid keeps only cells touching BC).
        coverage: Number(((total - outside) / total * (covered ?? 1)).toFixed(4)),
        values,
      })
    }
    areas.sort((a, b) => a.code.localeCompare(b.code))
    const table = {
      schemaVersion: 1,
      boundary: { id: boundary.id, label: boundary.label, boundarySetId: boundary.boundarySetId, sourceSha256: sha256(raw) },
      release: { id: pinned, url: base.href, title: manifest.title, scenario: manifest.scenario, attribution: manifest.attribution },
      method: 'Each band averaged over the polygon, every native 1/12-degree cell weighted by the area of the polygon it covers (planar in degrees, scaled by cos(latitude) per cell). Cells with no value in a band are left out and the rest re-weighted. Not population-weighted.',
      reportHorizons: manifest.reportHorizons,
      products: products.map(({ item, product }) => ({
        id: item.id,
        label: item.label,
        units: item.units,
        report: item.report,
        bands: product.bands.map((b) => ({
          horizon: b.horizon,
          percentile: b.percentile,
          measure: b.measure,
          baseline: b.baseline ?? null,
          season: b.season,
        })),
      })),
      areas,
    }
    const name = `${boundary.id}.json.gz`
    const bytes = gzipSync(Buffer.from(JSON.stringify(table)), { level: 9 })
    writeFileSync(join(OUT, name), bytes)
    files[name] = { bytes: bytes.length, sha256: sha256(bytes), areas: areas.length }
    const low = areas.filter((a) => a.coverage < 0.99)
    console.log(`${boundary.id}: ${areas.length} areas, ${bytes.length} bytes; under 99% coverage: ${low.map((a) => `${a.code} ${a.coverage}`).join(', ') || 'none'}`)
  }
  writeFileSync(
    join(OUT, 'manifest.json'),
    JSON.stringify({ schemaVersion: 1, release: pinned, releaseUrl: base.href, grid: GRID, products: products.length, files }, null, 2) + '\n',
  )
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
