/**
 * Reads a whole ArcGIS layer, and replaces a committed snapshot only with a whole one.
 *
 * ArcGIS answers a failed query with HTTP 200 and an `error` body, and a server may send fewer
 * rows a page than were asked for. A scraper that reads `features ?? []` and stops at a short page
 * therefore writes an empty or cut file over a good one. See README.md, "ArcGIS layers".
 */
import { mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises'
import path from 'node:path'

const PAGE_SIZE = 1000
/** A snapshot may lose this share of its rows before a person has to say that is right. */
const MAX_DROP = 0.2

async function fetchArcgisJson(url, { name, fetch, headers }) {
  const response = await fetch(url, { headers })
  if (!response.ok) throw new Error(`${name}: the server answered ${response.status} for ${url}`)
  const body = await response.json()
  if (body?.error) {
    const { code, message, details } = body.error
    throw new Error(`${name}: the service answered error ${code}: ${[message, ...(details ?? [])].join(' ')}`)
  }
  return body
}

/**
 * Every row of a layer that matches `params.where`, page by page, checked against the count the
 * service gives. Returns the first page's own properties with all `features`.
 */
export async function readArcgisLayer(
  layerUrl,
  { name = layerUrl, params = {}, pageSize = PAGE_SIZE, headers = {}, fetch = globalThis.fetch } = {},
) {
  const query = (extra) => `${layerUrl}/query?${new URLSearchParams({ where: '1=1', ...params, ...extra })}`
  const options = { name, fetch, headers }
  const { count } = await fetchArcgisJson(query({ f: 'json', returnGeometry: 'false', returnCountOnly: 'true' }), options)
  if (!Number.isInteger(count)) throw new Error(`${name}: the service gave no row count`)

  const features = []
  const ids = new Set()
  let first = null
  while (true) {
    const page = await fetchArcgisJson(
      query({ resultRecordCount: String(pageSize), resultOffset: String(features.length) }),
      options,
    )
    if (!Array.isArray(page.features)) throw new Error(`${name}: the service sent no list of features`)
    first ??= page
    for (const feature of page.features) {
      // A service that ignores the offset sends the first page again.
      if (feature.id != null && ids.has(feature.id)) throw new Error(`${name}: row ${feature.id} was sent twice`)
      if (feature.id != null) ids.add(feature.id)
      features.push(feature)
    }
    // Where the flag sits depends on the format and the server's version.
    const more = page.exceededTransferLimit || page.properties?.exceededTransferLimit
    if (!page.features.length || (!more && features.length >= count)) break
  }
  if (features.length < count) {
    throw new Error(`${name}: the service counts ${count} rows and sent ${features.length}`)
  }
  const { exceededTransferLimit: _flag, ...rest } = first
  return { ...rest, features }
}

async function rowsIn(file) {
  let text
  try {
    text = await readFile(file, 'utf8')
  } catch (error) {
    if (error.code === 'ENOENT') return 0
    throw error
  }
  const data = JSON.parse(text)
  return (Array.isArray(data) ? data : (data.features ?? [])).length
}

/**
 * Writes `data` (a FeatureCollection or an array of rows) over `file` in one step, so a stopped
 * run never leaves half a file. Refuses when the new snapshot has lost more than a fifth of the
 * rows; `allowDrop`, which the scrapers take as `--allow-drop`, is for a loss that was checked.
 */
export async function replaceSnapshot(file, data, { name = file, allowDrop = process.argv.includes('--allow-drop') } = {}) {
  const rows = (Array.isArray(data) ? data : data.features).length
  const before = await rowsIn(file)
  if (!allowDrop && rows < before * (1 - MAX_DROP)) {
    throw new Error(
      `${name}: ${rows} rows would replace ${before} in ${file}. Check the source, then run again with --allow-drop.`,
    )
  }
  await mkdir(path.dirname(file), { recursive: true })
  const partial = `${file}.partial`
  try {
    await writeFile(partial, `${JSON.stringify(data)}\n`)
    await rename(partial, file)
  } finally {
    await rm(partial, { force: true })
  }
  return rows
}

/** Syncs each `{ name, url, output }`. One that fails keeps its file and does not stop the others. */
export async function syncArcgisDatasets(datasets, options = {}) {
  const failures = []
  for (const { name, url, output } of datasets) {
    try {
      const params = { outFields: '*', outSR: '4326', f: 'geojson' }
      const collection = await readArcgisLayer(url, { name, params, pageSize: 2000, ...options })
      if (collection.type !== 'FeatureCollection') throw new Error(`${name}: the service sent no GeoJSON`)
      const rows = await replaceSnapshot(output, collection, { name, ...options })
      console.log(`${name}: wrote ${rows} features to ${output}`)
    } catch (error) {
      console.error(error.message)
      failures.push(name)
    }
  }
  if (failures.length) throw new Error(`Kept the old file for ${failures.length} of ${datasets.length}: ${failures.join(', ')}`)
}
