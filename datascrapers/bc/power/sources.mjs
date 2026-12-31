// Node entry point shared by the snapshot builder and native clients.
// Only these named queries are exposed. Callers never supply URLs, fields or filters.
import { readArcgisLayer } from '../../lib/arcgis-layer.mjs'

const city = 'https://services2.arcgis.com/CnkB6jCzAsyli34z/ArcGIS/rest/services/OpenData_RoadTraffic/FeatureServer'
const bcer = 'https://maps.gov.bc.ca/arcgis/rest/services/whse/bcgw_pub_whse_imagery_and_base_maps/MapServer'
const application = 'PTL_NUM,APPLICATION_NUMBER,APPLICATION_STATUS,REVISION_NUMBER'
const arcgis = {
  'pg-poles': [city + '/12', 'AssetID,Material', "SubType=5 AND AssetOwner=-3 AND LifeCycleStatus='ACT'"],
  'pg-lights': [city + '/247', 'AssetID,PoleAssID,Wattage', 'AssetOwner=-3'],
  'white-rock': [
    'https://maps.whiterockcity.ca/server/rest/services/opendata/Hydro_Power_Poles/MapServer/0',
    'Pole_Type',
    "Pole_Type='pwr_pole'",
  ],
  abbotsford: [
    'https://services8.arcgis.com/ZYlQy38aWlfDG1Qh/arcgis/rest/services/Engineering_Layers_External_Feature/FeatureServer/176',
    'ASSET_ID,LAMP_TYPE,WATTAGE',
  ],
  applications: [bcer + '/71', application + ',SEGMENT_NUMBER,LINE_TYPE'],
  'rights-of-way': [bcer + '/73', application + ',LAND_ID,AREA_TYPE'],
  tenures: [
    'https://delivery.maps.gov.bc.ca/arcgis/rest/services/mpcm/bcgwpub/MapServer/242',
    'INTRID_SID,TENURE_STATUS,TENURE_PURPOSE,TENURE_SUBPURPOSE,TENURE_STAGE',
    "(TENURE_PURPOSE='UTILITY' AND TENURE_SUBPURPOSE='ELECTRIC POWER LINE') OR (TENURE_PURPOSE IN ('WATERPOWER','WINDPOWER') AND TENURE_SUBPURPOSE='TRANSMISSION LINE')",
  ],
}
const wfs =
  'https://openmaps.gov.bc.ca/geo/pub/ows?service=WFS&version=2.0.0&request=GetFeature&typeNames=pub:WHSE_BASEMAPPING.GBA_TRANSMISSION_LINES_SP&outputFormat=application%2Fjson&count=10000&srsName=EPSG:4326&propertyName=TRANSMISSION_LINE_ID,CIRCUIT_NAME,SHAPE'
export const powerSources = Object.freeze(['transmission', ...Object.keys(arcgis)])

export function collection(rows, idField, allowed) {
  if (!Array.isArray(rows) || !rows.length) throw Error('Empty power layer')
  const ids = new Set()
  const features = rows.map(({ geometry, properties }) => {
    if (!geometry?.coordinates?.length) throw Error('Missing power geometry')
    const fields = Object.fromEntries(
      Object.entries(properties)
        .filter(([k, v]) => (!allowed || allowed.includes(k.toUpperCase())) && v != null && v !== '')
        .map(([k, v]) => [k.toUpperCase(), v]),
    )
    const id = fields[idField]
    if (id == null || ids.has(id)) throw Error('Missing or duplicate ' + idField)
    ids.add(id)
    return { type: 'Feature', properties: fields, geometry }
  })
  features.sort((a, b) => {
    const x = a.properties[idField],
      y = b.properties[idField]
    return x < y ? -1 : x > y ? 1 : 0
  })
  return { type: 'FeatureCollection', features }
}

export async function readPowerSource(key, { signal, fetch = globalThis.fetch } = {}) {
  if (!powerSources.includes(key)) throw Error('Unknown power layer')
  // Bound the whole read, even if a server keeps offering another page.
  const timeout = AbortSignal.timeout(240000)
  const deadline = signal ? AbortSignal.any([signal, timeout]) : timeout
  let remaining = 48 * 1024 * 1024
  const get = async (url) => {
    const response = await fetch(url, {
      signal: deadline,
      credentials: 'omit',
      redirect: 'error',
      headers: { Referer: 'https://pgmaps.ahmadjalil.com/' },
    })
    if (!response.ok || !response.body) throw Error(key + ' returned HTTP ' + response.status)
    const chunks = []
    for await (const chunk of response.body) {
      remaining -= chunk.length
      if (remaining < 0) throw Error('Power layer exceeds size limit')
      chunks.push(chunk)
    }
    return new Response(new Blob(chunks))
  }
  if (key === 'transmission') {
    const data = await (await get(wfs)).json()
    if (data.features?.length !== Number(data.numberMatched)) throw Error('Incomplete WFS response')
    return collection(data.features, 'TRANSMISSION_LINE_ID', ['TRANSMISSION_LINE_ID', 'CIRCUIT_NAME'])
  }
  const [url, fields, where = '1=1'] = arcgis[key]
  const params = {
    where,
    outFields: 'OBJECTID,' + fields,
    orderByFields: 'OBJECTID',
    returnGeometry: 'true',
    outSR: '4326',
    f: 'geojson',
  }
  const data = await readArcgisLayer(url, { params, name: key, fetch: get })
  // The Crown service counts records with no footprint. Account for them after pagination.
  const rows = key === 'tenures' ? data.features.filter((f) => f.geometry !== null) : data.features
  const result = collection(rows, 'OBJECTID', params.outFields.toUpperCase().split(','))
  if (key === 'tenures') result.unlocated = data.features.length - rows.length
  return result
}
