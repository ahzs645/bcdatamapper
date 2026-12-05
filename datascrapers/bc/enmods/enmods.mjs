/**
 * Pure build steps for the EnMoDS sampling-location snapshot.
 *
 * The catalogue publishes two tables: the sampling locations, and a "location
 * groups" table with one row per (authorization, location) pair. The second is
 * the first exploded by its `GROUP_NAMES` column plus each authorization's
 * description, so the snapshot keeps the locations once and the authorizations
 * as a lookup. `buildEnmods` refuses a pair of tables for which that is not
 * exactly true, so nothing in the groups table is dropped.
 */

/** RFC 4180 CSV: quoted fields may hold commas, quotes ("") and newlines. */
export function parseCsv(text) {
  const rows = []
  let row = []
  let field = ''
  let quoted = false
  let i = text.charCodeAt(0) === 0xfeff ? 1 : 0
  for (; i < text.length; i++) {
    const ch = text[i]
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          field += '"'
          i++
        } else {
          quoted = false
        }
      } else {
        field += ch
      }
    } else if (ch === '"') {
      quoted = true
    } else if (ch === ',') {
      row.push(field)
      field = ''
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++
      row.push(field)
      rows.push(row)
      row = []
      field = ''
    } else {
      field += ch
    }
  }
  if (quoted) throw new Error('CSV ends inside a quoted field')
  if (field !== '' || row.length) {
    row.push(field)
    rows.push(row)
  }
  const [header, ...body] = rows.filter((r) => !(r.length === 1 && r[0] === ''))
  if (!header) return []
  return body.map((values, index) => {
    if (values.length !== header.length) {
      throw new Error(`CSV row ${index + 2} has ${values.length} fields, header has ${header.length}`)
    }
    return Object.fromEntries(header.map((name, column) => [name, values[column]]))
  })
}

export const LOCATION_COLUMNS = [
  'ID',
  'NAME',
  'DESCRIPTION',
  'TYPE',
  'LATITUDE',
  'LONGITUDE',
  'ELEVATION',
  'ELEVATION_UNITS',
  'WELL_IDENTIFICATION_TAG_NO',
  'ESTABLISHED_DATE',
  'CLOSED_DATE',
  'OBSERVATION_COUNT',
  'FIELD_VISIT_COUNT',
  'LATEST_FIELD_VISIT',
  'GROUP_NAMES',
  'GEOREFERENCE_SOURCE',
  'WATERSHED_GROUP_CD',
  'WATERSHED_GROUP_NAME',
]

export const GROUP_COLUMNS = ['GROUP_NAME', 'GROUP_DESCRIPTION', 'GROUP_TYPE', 'LOCATION_ID']

const DATE_COLUMNS = new Set(['ESTABLISHED_DATE', 'CLOSED_DATE', 'LATEST_FIELD_VISIT'])
const NUMBER_COLUMNS = new Set(['ELEVATION', 'OBSERVATION_COUNT', 'FIELD_VISIT_COUNT'])
const COORDINATE_PRECISION = 6

function requireColumns(rows, columns, table) {
  if (!rows.length) throw new Error(`${table} is empty`)
  const missing = columns.filter((column) => !(column in rows[0]))
  if (missing.length) throw new Error(`${table} lacks columns: ${missing.join(', ')}`)
}

/** `2013/11/07` → `2013-11-07`; anything else is refused rather than guessed. */
function isoDate(value, column, id) {
  const match = /^(\d{4})[/-](\d{2})[/-](\d{2})$/.exec(value)
  if (!match) throw new Error(`${id}: ${column} "${value}" is not a YYYY/MM/DD date`)
  return `${match[1]}-${match[2]}-${match[3]}`
}

function number(value, column, id) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) throw new Error(`${id}: ${column} "${value}" is not a number`)
  return parsed
}

export function splitGroupNames(value) {
  return value
    .split(';')
    .map((name) => name.trim())
    .filter(Boolean)
}

function round(value) {
  const factor = 10 ** COORDINATE_PRECISION
  return Math.round(value * factor) / factor
}

function locationFeature(row) {
  const id = row.ID.trim()
  const properties = {}
  for (const column of LOCATION_COLUMNS) {
    if (column === 'LATITUDE' || column === 'LONGITUDE') continue
    const raw = (row[column] ?? '').trim()
    if (raw === '') continue
    if (column === 'GROUP_NAMES') properties[column] = splitGroupNames(raw)
    else if (DATE_COLUMNS.has(column)) properties[column] = isoDate(raw, column, id)
    else if (NUMBER_COLUMNS.has(column)) properties[column] = number(raw, column, id)
    else properties[column] = raw
  }
  properties.ID = id

  const lat = row.LATITUDE.trim()
  const lon = row.LONGITUDE.trim()
  let geometry = null
  if (lat !== '' || lon !== '') {
    const latitude = number(lat, 'LATITUDE', id)
    const longitude = number(lon, 'LONGITUDE', id)
    if (latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180) {
      throw new Error(`${id}: coordinate ${lat}, ${lon} is not on the globe`)
    }
    geometry = { type: 'Point', coordinates: [round(longitude), round(latitude)] }
  }
  return { type: 'Feature', geometry, properties }
}

const idOf = (feature) => feature.properties.ID
const byId = (a, b) => (idOf(a) < idOf(b) ? -1 : idOf(a) > idOf(b) ? 1 : 0)
const compareKeys = (a, b) => (a < b ? -1 : a > b ? 1 : 0)

/**
 * @param {Record<string,string>[]} locationRows the catalogue's locations CSV
 * @param {Record<string,string>[]} groupRows the catalogue's location groups CSV
 */
export function buildEnmods(locationRows, groupRows) {
  requireColumns(locationRows, LOCATION_COLUMNS, 'Locations CSV')
  requireColumns(groupRows, GROUP_COLUMNS, 'Location groups CSV')

  const features = locationRows.map(locationFeature).sort(byId)
  const ids = new Set()
  for (const feature of features) {
    if (ids.has(idOf(feature))) throw new Error(`Location ${idOf(feature)} is listed twice`)
    ids.add(idOf(feature))
  }

  const authorizations = new Map()
  const groupPairs = new Set()
  for (const row of groupRows) {
    const name = row.GROUP_NAME.trim()
    const entry = { description: row.GROUP_DESCRIPTION.trim(), type: row.GROUP_TYPE.trim() }
    const known = authorizations.get(name)
    if (known && (known.description !== entry.description || known.type !== entry.type)) {
      throw new Error(`Group ${name} has two descriptions: "${known.description}" and "${entry.description}"`)
    }
    authorizations.set(name, entry)
    groupPairs.add(`${name}\u0000${row.LOCATION_ID.trim()}`)
  }

  const locationPairs = new Set()
  for (const feature of features) {
    for (const name of feature.properties.GROUP_NAMES ?? []) locationPairs.add(`${name}\u0000${idOf(feature)}`)
  }
  const describe = (pair) => pair.replace('\u0000', ' at ')
  const onlyInGroups = [...groupPairs].filter((pair) => !locationPairs.has(pair))
  const onlyInLocations = [...locationPairs].filter((pair) => !groupPairs.has(pair))
  if (onlyInGroups.length || onlyInLocations.length) {
    throw new Error(
      'The groups table is not the locations table exploded by GROUP_NAMES: ' +
        `${onlyInGroups.length} pairs only in groups (${onlyInGroups.slice(0, 3).map(describe).join(', ')}), ` +
        `${onlyInLocations.length} only in locations (${onlyInLocations.slice(0, 3).map(describe).join(', ')})`,
    )
  }

  const sortedAuthorizations = Object.fromEntries(
    [...authorizations.entries()].sort(([a], [b]) => compareKeys(a, b)),
  )

  const typeCounts = {}
  for (const feature of features) {
    const type = feature.properties.TYPE ?? '(none)'
    typeCounts[type] = (typeCounts[type] ?? 0) + 1
  }

  return {
    locations: { type: 'FeatureCollection', features },
    authorizations: sortedAuthorizations,
    summary: {
      locations: features.length,
      withoutCoordinates: features.filter((feature) => !feature.geometry).length,
      withAuthorization: features.filter((feature) => feature.properties.GROUP_NAMES?.length).length,
      withSeveralAuthorizations: features.filter((feature) => (feature.properties.GROUP_NAMES?.length ?? 0) > 1)
        .length,
      authorizations: authorizations.size,
      authorizationLocationPairs: groupPairs.size,
      observations: features.reduce((sum, feature) => sum + (feature.properties.OBSERVATION_COUNT ?? 0), 0),
      types: Object.fromEntries(Object.entries(typeCounts).sort(([a, x], [b, y]) => y - x || compareKeys(a, b))),
    },
  }
}
