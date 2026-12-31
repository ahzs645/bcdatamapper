// The rules both PGMaps and PofBC rely on. See README.md. Run: npm run test:nation-registry
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const folder = new URL('./output/acknowledgement/', import.meta.url)
const text = (name) => readFileSync(new URL(name, folder), 'utf8')
const registry = JSON.parse(text('nation-registry.json'))
const federal = JSON.parse(text('federal-first-nations.json'))
const graph = JSON.parse(text('relationship-graph.json'))
const byId = new Map(registry.map((entry) => [entry.id, entry]))
const web = (url) => /^https?:\/\/\S+$/.test(url ?? '')

const FIELDS = new Set([
  'id', 'canonical', 'kind', 'government', 'bandNumber', 'partOf', 'treaty', 'graphNationId',
  'aliases', 'article', 'website', 'language', 'guidance',
])
const GUIDANCE = new Set(['suggested_wording', 'guidance', 'request_process', 'published_wording'])

test('every entry has one id of its own and only known fields', () => {
  assert.equal(byId.size, registry.length, 'an id is used twice')
  assert.equal(new Set(registry.map(({ canonical }) => canonical)).size, registry.length, 'a name is used twice')
  for (const entry of registry) {
    assert.match(entry.id, /^[a-z0-9]+(-[a-z0-9]+)*$/, entry.canonical)
    assert.deepEqual(Object.keys(entry).filter((key) => !FIELDS.has(key)), [], entry.id)
    assert.ok(entry.canonical && ['nation', 'people-group'].includes(entry.kind), entry.id)
    assert.ok(entry.website === undefined || web(entry.website), `${entry.id}: website`)
    assert.ok(!(entry.aliases ?? []).includes(entry.canonical), `${entry.id}: its own name is an alias`)
    assert.equal(new Set(entry.aliases).size, (entry.aliases ?? []).length, `${entry.id}: an alias is given twice`)
    for (const { quote, url, kind } of entry.guidance ?? [])
      assert.ok(quote && web(url) && GUIDANCE.has(kind), `${entry.id}: guidance`)
  }
})

test('the registry and the relationship graph give a Nation the same id and name', () => {
  const nations = new Map(graph.nations.map((nation) => [nation.id, nation]))
  for (const { id, canonical, graphNationId } of registry) {
    if (nations.has(id)) assert.equal(graphNationId, id, `${id} is in the graph: give its graphNationId`)
    if (!graphNationId) continue
    assert.equal(id, graphNationId, canonical)
    assert.equal(nations.get(graphNationId)?.preferredName, canonical, id)
  }
  for (const group of graph.peopleGroups)
    assert.ok(!byId.has(group.id) || byId.get(group.id).kind === 'people-group', `${group.id} is a people in the graph`)
})

test('every First Nation in the federal listing is one entry', () => {
  const numbers = registry.map(({ bandNumber }) => bandNumber).filter(Boolean)
  assert.equal(new Set(numbers).size, numbers.length, 'a band number is used twice')
  assert.deepEqual(federal.bands.filter(({ number }) => !numbers.includes(number)), [])
  // The provincial layer calls both of these "Liard First Nation". They are two First Nations.
  assert.equal(byId.get('liard').bandNumber, '502')
  assert.equal(byId.get('daylu-dena-council').bandNumber, '1059')
})

test('governments, villages and treaties agree with each other', () => {
  for (const { id, kind, government, bandNumber, partOf, treaty } of registry) {
    if (government === undefined) {
      assert.deepEqual([bandNumber, partOf, treaty], [undefined, undefined, undefined], `${id}: needs a government`)
      continue
    }
    assert.equal(kind, 'nation', id)
    assert.ok(['first-nation', 'nation-government'].includes(government), id)
    if (government === 'first-nation') assert.match(bandNumber ?? '', /^\d{3,4}$/, id)
    else assert.equal(bandNumber, undefined, id)
    if (partOf) assert.equal(byId.get(partOf)?.government, 'nation-government', `${id}: part of ${partOf}`)
    if (treaty) {
      assert.ok(treaty.name, id)
      assert.match(treaty.effective, /^\d{4}-\d{2}-\d{2}$/, id)
    }
  }
})

test('the registry stays one entry to a line, so a correction is a one-line change', () => {
  const lines = text('nation-registry.json').trim().split('\n')
  assert.equal(lines.length, registry.length + 2)
  for (const [at, line] of lines.slice(1, -1).entries())
    assert.deepEqual(JSON.parse(line.replace(/,$/, '')), registry[at])
})
