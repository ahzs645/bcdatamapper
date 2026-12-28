/**
 * Environmental Monitoring Data System (EnMoDS) sampling locations.
 *
 * Reads the BC Data Catalogue's two EnMoDS location CSVs (the same records the
 * province's "EnMoDS Location Viewer" ArcGIS app draws from its hosted layers)
 * and writes one deterministic snapshot:
 *
 *   output/enmods_locations.geojson.gz      every location, `GROUP_NAMES` an array
 *   output/enmods_authorizations.json.gz    authorization number → holder and type
 *   output/manifest.json                    source, licence, counts and sizes
 *
 * Location IDs are the legacy EMS IDs (`E…`), so the EMS results and the air
 * station list join on them. Locations the source gives no coordinates for are
 * kept with a null geometry.
 */
import { mkdir, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { gzipSync } from 'node:zlib'
import { buildEnmods, parseCsv } from './enmods.mjs'

const OUTPUT_DIR = join(dirname(fileURLToPath(import.meta.url)), 'output')
const CATALOGUE = 'https://catalogue.data.gov.bc.ca'

/** Catalogue package and resource ids; the download URL is read from the catalogue each run. */
const SOURCES = {
  locations: {
    package: 'environmental-monitoring-data-system-enmods-spatial-sampling-locations',
    resource: 'e9b3198c-ad83-446e-af5f-3ebac43ab7be',
    warehouseLayer: 'WHSE_ENVIRONMENTAL_MONITORING.EMDS_MONITORING_LOCNS_SP',
  },
  groups: {
    package: 'environmental-monitoring-data-system-enmods-spatial-sampling-location-groups',
    resource: '7765cf41-bddf-4d48-89bf-a57ea67d0815',
    warehouseLayer: 'WHSE_ENVIRONMENTAL_MONITORING.EMDS_MONITORING_LOCN_GROUPS_SP',
  },
}

async function fetchWithRetry(url, read) {
  let lastError
  for (let attempt = 1; attempt <= 4; attempt++) {
    try {
      const response = await fetch(url)
      if (!response.ok) throw new Error(`HTTP ${response.status}`)
      return await read(response)
    } catch (error) {
      lastError = error
      if (attempt < 4) await new Promise((resolve) => setTimeout(resolve, 3000 * attempt))
    }
  }
  throw new Error(`Failed to fetch ${url}: ${lastError.message}`)
}

async function readSource(source) {
  const pkg = await fetchWithRetry(
    `${CATALOGUE}/api/3/action/package_show?id=${encodeURIComponent(source.package)}`,
    (response) => response.json(),
  )
  const resource = pkg.result.resources.find((entry) => entry.id === source.resource)
  if (!resource?.url) throw new Error(`Catalogue package ${source.package} no longer lists resource ${source.resource}`)
  const { text, lastModified } = await fetchWithRetry(resource.url, async (response) => ({
    text: await response.text(),
    lastModified: response.headers.get('last-modified'),
  }))
  return {
    rows: parseCsv(text),
    meta: {
      package: `${CATALOGUE}/dataset/${source.package}`,
      title: pkg.result.title,
      licence: pkg.result.license_title,
      licenceUrl: pkg.result.license_url,
      resource: resource.name,
      url: resource.url,
      warehouseLayer: source.warehouseLayer,
      lastModified: lastModified ? new Date(lastModified).toISOString() : null,
      bytes: Buffer.byteLength(text),
    },
  }
}

const gzipJson = (value) => gzipSync(Buffer.from(JSON.stringify(value)), { level: 9 })

async function main() {
  const [locations, groups] = await Promise.all([readSource(SOURCES.locations), readSource(SOURCES.groups)])
  const built = buildEnmods(locations.rows, groups.rows)

  const files = {
    locations: { name: 'enmods_locations.geojson.gz', bytes: gzipJson(built.locations) },
    authorizations: { name: 'enmods_authorizations.json.gz', bytes: gzipJson(built.authorizations) },
  }

  await mkdir(OUTPUT_DIR, { recursive: true })
  for (const file of Object.values(files)) await writeFile(join(OUTPUT_DIR, file.name), file.bytes)

  const manifest = {
    source: 'BC Environmental Monitoring Data System (EnMoDS), Ministry of Environment and Parks',
    viewer: 'https://experience.arcgis.com/experience/4a3bef7e2fe548ae8ec345af94611028',
    licence: locations.meta.licence,
    licenceUrl: locations.meta.licenceUrl,
    sources: { locations: locations.meta, groups: groups.meta },
    generatedAt: new Date().toISOString(),
    files: Object.fromEntries(
      Object.entries(files).map(([key, file]) => [key, { path: file.name, gzipBytes: file.bytes.length }]),
    ),
    notes: [
      'Location IDs are the legacy EMS monitoring location IDs; EMS results and air station EMS_IDs join on them.',
      'GROUP_NAMES lists the authorization numbers a location belongs to; enmods_authorizations gives each one\'s holder and type. The catalogue groups table is exactly these pairs and is not stored again.',
      'Locations without coordinates in the source are kept with a null geometry.',
      'Dates are the source\'s calendar dates (YYYY-MM-DD); WATERSHED_GROUP_CD is the Freshwater Atlas watershed group.',
    ],
    ...built.summary,
  }
  await writeFile(join(OUTPUT_DIR, 'manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`)

  console.log(
    `EnMoDS: ${built.summary.locations} locations (${built.summary.withoutCoordinates} without coordinates), ` +
      `${built.summary.authorizations} authorizations; ` +
      Object.values(files)
        .map((file) => `${file.name} ${(file.bytes.length / 1e6).toFixed(2)} MB`)
        .join(', '),
  )
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
