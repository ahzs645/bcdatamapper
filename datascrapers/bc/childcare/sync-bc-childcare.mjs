import { readChildcare, LAYER_URL } from './source.mjs'
import { writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { replaceSnapshot } from '../../lib/arcgis-layer.mjs'

const CHILDCARE_DIR = path.dirname(fileURLToPath(import.meta.url))
const OUTPUT_DIR = path.join(CHILDCARE_DIR, 'output')
const OUTPUT_GEOJSON = path.join(OUTPUT_DIR, 'bc_childcare_locations.geojson')
const OUTPUT_MANIFEST = path.join(OUTPUT_DIR, 'manifest.json')

const METADATA_URL =
  'https://catalogue.data.gov.bc.ca/dataset/4cc207cc-ff03-44f8-8c5f-415af5224646'
const MAP_URL = 'https://maps.gov.bc.ca/ess/hm/ccf/'
const CSV_URL =
  'https://catalogue.data.gov.bc.ca/dataset/4cc207cc-ff03-44f8-8c5f-415af5224646/resource/9a9f14e1-03ea-4a11-936a-6e77b15eeb39/download/childcare_locations.csv'

async function main() {
  const geojson = await readChildcare()
  const { features } = geojson
  const manifest = {
    generatedAt: new Date().toISOString(),
    coverage: 'Prince George, BC',
    outputs: {
      walkabilitySupplement: '/data/walkability/supplemental/bc_childcare_locations.geojson',
      walkabilitySource: '/data/walkability/source/data/supplemental/bc_childcare_locations.geojson',
    },
    sources: {
      map: MAP_URL,
      arcgisLayer: LAYER_URL,
      metadata: METADATA_URL,
      csvResource: CSV_URL,
    },
    featureCount: features.length,
    license: 'Open Government Licence - British Columbia',
  }

  await replaceSnapshot(OUTPUT_GEOJSON, geojson, { name: 'BC child care' })
  await writeFile(OUTPUT_MANIFEST, `${JSON.stringify(manifest, null, 2)}\n`)
  console.log(`BC child care: wrote ${features.length} features to ${OUTPUT_GEOJSON}`)
}

main().catch((error) => {
  console.error(error)
  process.exit(1)
})
