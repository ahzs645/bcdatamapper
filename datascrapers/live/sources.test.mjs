import assert from 'node:assert/strict'
import test from 'node:test'
import { gunzipSync } from 'node:zlib'
import { boundedReader, livePaths, readLiveFile } from './sources.mjs'

const row = {
  type: 'Feature',
  id: 1,
  geometry: { type: 'Point', coordinates: [-122.7, 53.9] },
  properties: { OCCUPANT_NAME: 'Test', FACILITY_ID: 1, EXTRA: true },
}
const layer = { type: 'FeatureCollection', features: [row] }
function mock(count = 1, page = layer) {
  return async (url, init) => {
    assert.equal(init.credentials, 'omit')
    assert.equal(init.redirect, 'error')
    assert.equal(init.cache, 'no-store')
    assert.ok(init.signal)
    return Response.json(new URL(url).searchParams.has('returnCountOnly') ? { count } : page)
  }
}

test('reads only registered city, heat and child care layers with the scraper schema', async () => {
  assert.equal(new Set(livePaths).size, livePaths.length)
  for (const path of livePaths.filter((p) => p.endsWith('.geojson'))) {
    const data = JSON.parse(await readLiveFile(path, { fetch: mock() }))
    if (path.includes('childcare')) {
      assert.equal(data.features[0].properties.name, 'Test')
      assert.equal(data.features[0].properties.EXTRA, undefined)
      assert.ok(Number.isFinite(data.features[0].properties.x_26910))
    } else assert.deepEqual(data, layer)
  }
  for (const path of ['https://example.com', '../citypg/roads.geojson', 'citypg/roads.geojson?x=1']) {
    await assert.rejects(readLiveFile(path, { fetch: assert.fail }), /Unknown/)
  }
})
test('aborts, malformed JSON, ArcGIS errors, short and duplicate pages never return partial data', async () => {
  const path = 'citypg/roads.geojson'
  for (const fetch of [
    mock(2),
    mock(1, { error: { code: 500 } }),
    mock(0, { ...layer, features: [] }),
    async () => new Response('bad'),
    async () => new Response('not found', { status: 404 }),
  ]) {
    await assert.rejects(readLiveFile(path, { fetch }))
  }
  await assert.rejects(readLiveFile(path, { fetch: assert.fail, signal: AbortSignal.abort() }), /abort/i)
  await assert.rejects(boundedReader(async () => new Response('four'), new AbortController().signal, 3)('x'), /size/)
})
test('snow feeds preserve the plain and gzipped file contracts', async () => {
  const csv = 'Snow Course Name, Number, Date of Survey, Water Equiv. mm\nTEST,1,2026/01/01,20\n'
  const fetch = async () => new Response(csv)
  assert.equal(String(await readLiveFile('snow-survey/manual-current.csv', { fetch })), csv)
  assert.equal(String(gunzipSync(await readLiveFile('snow-survey/manual-archive.csv.gz', { fetch }))), csv)
  await assert.rejects(readLiveFile('snow-survey/manual-current.csv', { fetch: async () => new Response('<html>') }))
})
