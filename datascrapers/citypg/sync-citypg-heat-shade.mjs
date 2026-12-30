import { heatLayers } from './sources.mjs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { syncArcgisDatasets } from '../lib/arcgis-layer.mjs'

const CITYPG_DIR = path.dirname(fileURLToPath(import.meta.url))
const OUTPUT_DIR = path.join(CITYPG_DIR, 'source', 'heat-shade')

const datasets = heatLayers.map(layer => ({ ...layer, output: path.join(OUTPUT_DIR, path.basename(layer.output)) }))
syncArcgisDatasets(datasets).catch((error) => {
  console.error(error)
  process.exit(1)
})
