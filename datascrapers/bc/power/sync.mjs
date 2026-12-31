import { readFile, writeFile, rename, mkdir } from 'node:fs/promises'
import { gzipSync, gunzipSync } from 'node:zlib'
import { resolve, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { collection, powerSources, readPowerSource } from './sources.mjs'

const files = {
  towers: 'OSM_ID',
  poles: 'OSM_ID',
  lines: 'OSM_ID',
  minor: 'OSM_ID',
  cables: 'OSM_ID',
  'dnv-towers': 'GLOBALID',
  'dnv-lights': 'ASSET_ID',
  'canvec-lines': 'FEATURE_ID',
  'canvec-stations': 'FEATURE_ID',
  'canvec-sites': 'FEATURE_ID',
}
const dir = fileURLToPath(new URL('./output/', import.meta.url))
const raw = process.argv[2]
const requested = process.argv.slice(3).filter((k) => k !== '--allow-drop')
const keys = requested.length ? requested : [...powerSources, ...Object.keys(files)]
await mkdir(dir, { recursive: true })
for (const key of keys) {
  try {
    const data = Object.hasOwn(files, key)
      ? collection(JSON.parse(await readFile(resolve(raw, key + '.json'), 'utf8')), files[key])
      : await readPowerSource(key)
    const path = join(dir, key + '.geojson.gz')
    const old = await readFile(path).catch((e) => {
      if (e.code !== 'ENOENT') throw e
    })
    if (
      old &&
      data.features.length < 0.8 * JSON.parse(gunzipSync(old)).features.length &&
      !process.argv.includes('--allow-drop')
    )
      throw Error('Lost more than a fifth of rows. Check before using --allow-drop.')
    const bytes = gzipSync(JSON.stringify(data), { level: 9 })
    await writeFile(path + '.tmp', bytes)
    await rename(path + '.tmp', path)
    console.log(key, data.features.length, bytes.length)
  } catch (error) {
    process.exitCode = 1
    console.error(key, error.message, error.cause?.message ?? '')
  }
}
