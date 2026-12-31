// Public, fixed reads that reproduce a PGMaps snapshot without the CLI's file writes.
// The request is a published file name. Endpoint, query and transformation stay here.
import { gzipSync } from 'node:zlib'
import { readArcgisLayer } from '../lib/arcgis-layer.mjs'
import { cityLayers, heatLayers, ROAD_LAYER_URL } from '../citypg/sources.mjs'
import { readChildcare } from '../bc/childcare/source.mjs'
import { CURRENT_CSV, ARCHIVE_CSV } from '../bc/snow-survey/feeds.mjs'

const layers = new Map(
  [
    ...cityLayers,
    ...heatLayers,
    { name: 'Road centre lines', url: ROAD_LAYER_URL, output: 'public/data/citypg/roads.geojson' },
  ].map((layer) => [layer.output.slice('public/data/'.length), layer]),
)
const childcare = [
  'walkability/supplemental/bc_childcare_locations.geojson',
  'walkability/source/data/supplemental/bc_childcare_locations.geojson',
]
const snow = new Map([
  ['snow-survey/manual-current.csv', CURRENT_CSV],
  ['snow-survey/manual-archive.csv.gz', ARCHIVE_CSV],
])
export const livePaths = Object.freeze([...layers.keys(), ...childcare, ...snow.keys()])

// One budget for the count and every page. Never pass cookies or follow a service redirect.
export function boundedReader(fetch, signal, limit = 64 * 1024 * 1024) {
  let remaining = limit
  let requests = 0
  return async (url) => {
    signal.throwIfAborted()
    if (++requests > 96) throw Error('Too many pages')
    const response = await fetch(url, { signal, credentials: 'omit', redirect: 'error', cache: 'no-store' })
    if (response.status !== 200 || !response.body || response.headers.get('content-type')?.includes('text/html')) {
      await response.body?.cancel()
      throw Error('Service did not return a complete file')
    }
    const chunks = []
    for await (const chunk of response.body) {
      signal.throwIfAborted()
      remaining -= chunk.byteLength
      if (remaining < 0) throw Error('Data exceeds size limit')
      chunks.push(chunk)
    }
    return new Response(new Blob(chunks))
  }
}

export async function readLiveFile(path, { signal, fetch = globalThis.fetch } = {}) {
  const timeout = AbortSignal.timeout(20000)
  const get = boundedReader(fetch, signal ? AbortSignal.any([timeout, signal]) : timeout)
  if (snow.has(path)) {
    const text = (await (await get(snow.get(path))).text()).trimEnd() + '\n'
    if (
      !/^Snow Course Name,\s*Number,.*Date of Survey,.*Water Equiv/i.test(text) ||
      !/\n.+,\d{4}\/\d{2}\/\d{2},/.test(text)
    ) {
      throw Error('Unrecognized snow survey')
    }
    return path.endsWith('.gz') ? gzipSync(text) : Buffer.from(text)
  }
  let data
  if (childcare.includes(path)) {
    data = await readChildcare(get)
  } else {
    const layer = layers.get(path)
    if (!layer) throw Error('Unknown BCDataMapper file')
    data = await readArcgisLayer(layer.url, {
      fetch: get,
      name: layer.name,
      params: { outFields: '*', outSR: '4326', f: 'geojson' },
      pageSize: 2000,
    })
  }
  if (
    data?.type !== 'FeatureCollection' ||
    !data.features.length ||
    data.features.some((f) => f?.type !== 'Feature' || !f.properties || (f.geometry && !f.geometry.coordinates?.length))
  ) {
    throw Error('Invalid GIS data')
  }
  return Buffer.from(JSON.stringify(data) + '\n')
}
