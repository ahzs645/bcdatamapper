import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { gunzipSync } from 'node:zlib'
import { collection, powerSources, readPowerSource } from './sources.mjs'

const point = { type: 'Point', coordinates: [-122, 54] }
const row = { geometry: point, properties: { OBJECTID: 1, AssetID: 'A', USERID: 'omit' } }

test('public queries are fixed and return only the stated fields', async () => {
  const calls = []
  const fetch = async (url, init) => {
    calls.push(url)
    assert.equal(init.redirect, 'error')
    assert.equal(init.credentials, 'omit')
    return Response.json(calls.length === 1 ? { count: 1 } : { features: [row] })
  }
  await assert.rejects(readPowerSource('https://example.com', { fetch }), /Unknown/)
  const data = await readPowerSource('pg-poles', { fetch })
  assert.equal(calls.length, 2)
  assert.equal(new URL(calls[1]).searchParams.get('where'), "SubType=5 AND AssetOwner=-3 AND LifeCycleStatus='ACT'")
  assert.deepEqual(data.features[0].properties, { OBJECTID: 1, ASSETID: 'A' })
  assert.throws(() => collection([row, row], 'OBJECTID'), /duplicate/)
  await assert.rejects(
    readPowerSource('transmission', { fetch: async () => Response.json({ numberMatched: 2, features: [row] }) }),
    /Incomplete/,
  )
})

test('all catalogue layers have a usable snapshot and restricted sources have none', async () => {
  const read = (key) => readFile(new URL('./output/' + key, import.meta.url))
  const { sources } = JSON.parse(await read('sources.json'))
  assert.equal(new Set(sources.map((s) => s.id)).size, 48)
  const ids = sources.flatMap((s) => s.layers)
  assert.equal(new Set(ids).size, 18)
  for (const name of powerSources) assert.ok(ids.includes(name))
  for (const source of sources) {
    if (!['Validation', 'Core', 'Planning'].includes(source.use)) assert.equal(source.layers.length, 0)
    for (const key of source.layers) {
      const data = JSON.parse(gunzipSync(await read(key + '.geojson.gz')))
      assert.ok(data.features.length)
      for (const f of data.features) {
        let p = f.geometry.coordinates
        while (Array.isArray(p[0])) p = p[0]
        assert.ok(p[0] > -142 && p[0] < -112 && p[1] > 47 && p[1] < 61, key)
        if (key === 'transmission') assert.ok(!('VOLTAGE' in f.properties))
        if (key === 'lines' || key === 'minor')
          assert.ok(['unknown', 'low', '69000', '138000', '230000', '500000'].includes(f.properties.BAND))
      }
    }
  }
})
