import assert from 'node:assert/strict'
import { test } from 'node:test'
import { buildEnmods, parseCsv } from './enmods.mjs'

const LOCATIONS = `ID,NAME,DESCRIPTION,TYPE,LATITUDE,LONGITUDE,ELEVATION,ELEVATION_UNITS,WELL_IDENTIFICATION_TAG_NO,ESTABLISHED_DATE,CLOSED_DATE,OBSERVATION_COUNT,FIELD_VISIT_COUNT,LATEST_FIELD_VISIT,GROUP_NAMES,GEOREFERENCE_SOURCE,WATERSHED_GROUP_CD,WATERSHED_GROUP_NAME
E2,Outfall,"Pipe, ""north""
end",Outfall,54.1234567,-122.7654321,610,metre,,2013/11/07,,12,3,2026/11/08,"10; 20",GPS,UFRA,Upper Fraser
E1,No place,,Well,,,,,,2001/01/02,2004/05/06,0,0,,"20",,,
`

const GROUPS = `GROUP_NAME,GROUP_DESCRIPTION,GROUP_TYPE,LOCATION_ID,LOCATION_NAME,LOCATION_LATITUDE,LOCATION_LONGITUDE,WATERSHED_GROUP_CD,WATERSHED_GROUP_NAME
"10",HOLDER A,Authorization,E2,Outfall,"54.1",-122.7,UFRA,Upper Fraser
"20",HOLDER B,Authorization,E2,Outfall,"54.1",-122.7,UFRA,Upper Fraser
"20",HOLDER B,Authorization,E1,No place,,,,
`

test('parseCsv keeps quoted commas, quotes and newlines', () => {
  const rows = parseCsv(LOCATIONS)
  assert.equal(rows.length, 2)
  assert.equal(rows[0].DESCRIPTION, 'Pipe, "north"\nend')
  assert.equal(rows[0].GROUP_NAMES, '10; 20')
})

test('buildEnmods keeps every location and folds the groups table into a lookup', () => {
  const built = buildEnmods(parseCsv(LOCATIONS), parseCsv(GROUPS))
  const [first, second] = built.locations.features
  assert.equal(first.properties.ID, 'E1')
  assert.equal('id' in first, false)
  assert.equal(first.geometry, null)
  assert.deepEqual(first.properties, {
    ID: 'E1',
    NAME: 'No place',
    TYPE: 'Well',
    ESTABLISHED_DATE: '2001-01-02',
    CLOSED_DATE: '2004-05-06',
    OBSERVATION_COUNT: 0,
    FIELD_VISIT_COUNT: 0,
    GROUP_NAMES: ['20'],
  })
  assert.deepEqual(second.geometry, { type: 'Point', coordinates: [-122.765432, 54.123457] })
  assert.deepEqual(second.properties.GROUP_NAMES, ['10', '20'])
  assert.equal(second.properties.ELEVATION, 610)
  assert.deepEqual(built.authorizations, {
    10: { description: 'HOLDER A', type: 'Authorization' },
    20: { description: 'HOLDER B', type: 'Authorization' },
  })
  assert.equal(built.summary.withSeveralAuthorizations, 1)
  assert.equal(built.summary.authorizationLocationPairs, 3)
})

test('buildEnmods refuses a groups table the locations do not account for', () => {
  const extra = `${GROUPS}"30",HOLDER C,Authorization,E1,No place,,,,\n`
  assert.throws(() => buildEnmods(parseCsv(LOCATIONS), parseCsv(extra)), /1 pairs only in groups/)
})

test('buildEnmods refuses a date it would have to guess', () => {
  const bad = LOCATIONS.replace('2013/11/07', '07/11/2013')
  assert.throws(() => buildEnmods(parseCsv(bad), parseCsv(GROUPS)), /not a YYYY\/MM\/DD date/)
})
