import assert from 'node:assert/strict'
import { mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { test } from 'node:test'
import { readArcgisLayer, replaceSnapshot, syncArcgisDatasets } from './arcgis-layer.mjs'

/** A service of `total` rows that sends at most `most` a page. */
function service(total, { most = total, count = total, ignoreOffset = false, flag = 'top' } = {}) {
  return async (url) => {
    const query = new URL(url).searchParams
    if (query.get('returnCountOnly')) return Response.json({ count })
    const offset = ignoreOffset ? 0 : Number(query.get('resultOffset'))
    const size = Math.min(most, Number(query.get('resultRecordCount')))
    const features = Array.from({ length: Math.max(0, Math.min(size, total - offset)) }, (_, i) => ({
      type: 'Feature',
      id: offset + i + 1,
    }))
    const more = offset + features.length < total
    return Response.json({
      type: 'FeatureCollection',
      ...(more && flag === 'top' ? { exceededTransferLimit: true } : {}),
      ...(more && flag === 'nested' ? { properties: { exceededTransferLimit: true } } : {}),
      features,
    })
  }
}
const URL_ = 'https://example.test/FeatureServer/0'
const folder = async (t) => {
  const dir = await mkdtemp(path.join(tmpdir(), 'arcgis-'))
  t.after(() => rm(dir, { recursive: true }))
  return dir
}
const collection = (count) => ({ type: 'FeatureCollection', features: Array.from({ length: count }, () => ({})) })

test('reads every page when the server sends fewer rows than were asked for', async () => {
  for (const flag of ['top', 'nested', 'none']) {
    const layer = await readArcgisLayer(URL_, { pageSize: 2000, fetch: service(2500, { most: 1000, flag }) })
    assert.equal(layer.features.length, 2500, flag)
    assert.equal('exceededTransferLimit' in layer, false)
  }
})

test('accepts a layer the service says is empty', async () => {
  assert.deepEqual((await readArcgisLayer(URL_, { fetch: service(0) })).features, [])
})

test('refuses an error sent with status 200', async () => {
  const fetch = async () => Response.json({ error: { code: 400, message: 'Invalid field', details: ['X'] } })
  await assert.rejects(readArcgisLayer(URL_, { name: 'Trees', fetch }), /Trees.*400.*Invalid field X/)
})

test('refuses a short read, a repeated page and a missing count', async () => {
  await assert.rejects(readArcgisLayer(URL_, { fetch: service(10, { count: 12 }) }), /counts 12 rows and sent 10/)
  await assert.rejects(readArcgisLayer(URL_, { fetch: service(10, { most: 5, ignoreOffset: true }) }), /sent twice/)
  await assert.rejects(readArcgisLayer(URL_, { fetch: async () => Response.json({}) }), /no row count/)
})

test('keeps the committed file when the new one lost many rows', async (t) => {
  const file = path.join(await folder(t), 'rows.geojson')
  await replaceSnapshot(file, collection(100))
  await assert.rejects(replaceSnapshot(file, collection(79)), /79 rows would replace 100/)
  await assert.rejects(replaceSnapshot(file, collection(0)), /0 rows would replace 100/)
  assert.equal(JSON.parse(await readFile(file)).features.length, 100)
  assert.equal(await replaceSnapshot(file, collection(85)), 85)
  assert.equal(await replaceSnapshot(file, collection(3), { allowDrop: true }), 3)
  assert.deepEqual(await readdir(path.dirname(file)), ['rows.geojson'])
})

test('one failing layer keeps its file, and the others are still written', async (t) => {
  const dir = await folder(t)
  const [bad, good] = ['bad', 'good'].map((id) => path.join(dir, `${id}.geojson`))
  await writeFile(bad, JSON.stringify(collection(4)))
  const fetch = async (url) =>
    url.includes('/bad/') ? Response.json({ error: { code: 500, message: 'Down' } }) : service(7)(url)
  const datasets = [
    { name: 'Bad', url: 'https://example.test/bad/0', output: bad },
    { name: 'Good', url: 'https://example.test/good/0', output: good },
  ]
  t.mock.method(console, 'error', () => {})
  t.mock.method(console, 'log', () => {})
  await assert.rejects(syncArcgisDatasets(datasets, { fetch }), /1 of 2: Bad/)
  assert.equal(JSON.parse(await readFile(bad)).features.length, 4)
  assert.equal(JSON.parse(await readFile(good)).features.length, 7)
})
