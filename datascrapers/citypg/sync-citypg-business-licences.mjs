import { writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { readArcgisLayer, replaceSnapshot } from '../lib/arcgis-layer.mjs'

export const CITYPG_BUSINESS_LICENCE_LAYER =
  'https://services2.arcgis.com/CnkB6jCzAsyli34z/arcgis/rest/services/Business_License/FeatureServer/0'

const CITYPG_DIR = path.dirname(fileURLToPath(import.meta.url))
const OUTPUT_DIR = path.join(CITYPG_DIR, 'source', 'business-licences')
const OUTPUT_JSON = path.join(OUTPUT_DIR, 'business_licences_detailed.json')
const OUTPUT_MANIFEST = path.join(OUTPUT_DIR, 'manifest.json')
const OUT_FIELDS = 'LicenceNumber,DateFrom,DateTo,TradeName,LicenceDesc,LicenceCategory,Unit,Address,StreeName'

export async function fetchCityPgBusinessLicences() {
  const { features } = await readArcgisLayer(CITYPG_BUSINESS_LICENCE_LAYER, {
    name: 'CityPG business licences',
    params: { outFields: OUT_FIELDS, returnGeometry: 'false', f: 'json' },
    headers: { 'user-agent': 'PGMaps bcdatamapper CityPG scraper' },
  })
  return features.map((feature) => feature.attributes ?? {})
}

export async function syncCityPgBusinessLicences() {
  const rows = await fetchCityPgBusinessLicences()
  const generatedAt = new Date().toISOString()
  await replaceSnapshot(OUTPUT_JSON, rows, { name: 'CityPG business licences' })
  await writeFile(
    OUTPUT_MANIFEST,
    `${JSON.stringify(
      {
        generatedAt,
        source: {
          name: 'City of Prince George Business License',
          url: CITYPG_BUSINESS_LICENCE_LAYER,
          fields: OUT_FIELDS.split(','),
        },
        outputs: {
          businessLicencesDetailed: path.relative(CITYPG_DIR, OUTPUT_JSON).split(path.sep).join('/'),
        },
        rowCount: rows.length,
      },
      null,
      2,
    )}\n`,
  )
  console.log(`CityPG detailed business licences: ${rows.length}`)
  console.log(`Wrote ${OUTPUT_JSON}`)
  return rows
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  syncCityPgBusinessLicences().catch((error) => {
    console.error(error)
    process.exit(1)
  })
}
