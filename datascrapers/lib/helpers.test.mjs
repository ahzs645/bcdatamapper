import assert from 'node:assert/strict'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { sha256, sha256File } from './checksum.mjs'
import { csvRows, parseCsv, splitCsvLine } from './csv.mjs'
import { countPositions } from './geometry.mjs'
import { prettyBytes, runPool } from './run.mjs'

test('csvRows reads quotes, commas and line breaks inside fields, and any line ending', () => {
  assert.deepEqual(csvRows('\uFEFFa,b\r\n"x, ""y""","1\n2"\r\n\r\n3,\r4,5'), [
    ['a', 'b'],
    ['x, "y"', '1\n2'],
    ['3', ''],
    ['4', '5'],
  ])
  assert.equal(csvRows('a,"b').length, 1)
  assert.throws(() => csvRows('a,"b', { strict: true }), /inside a quoted field/)
})

test('an empty quoted field is empty, not a quote mark', () => {
  assert.deepEqual(splitCsvLine('1,"",3'), ['1', '', '3'])
  assert.deepEqual(splitCsvLine('"","a ""b"""'), ['', 'a "b"'])
  assert.deepEqual(splitCsvLine(''), [''])
  assert.deepEqual(splitCsvLine('a,,'), ['a', '', ''])
})

test('parseCsv names fields by trimmed header, fills missing ones and leaves out empty rows', () => {
  assert.deepEqual(parseCsv('id , name\n1, A \n,\n2\n'), [
    { id: '1', name: ' A ' },
    { id: '2', name: '' },
  ])
  assert.deepEqual(parseCsv('id,name\n1, A ', { trim: true }), [{ id: '1', name: 'A' }])
  assert.deepEqual(parseCsv(''), [])
})

test('a file and its bytes have one checksum', async () => {
  const folder = await mkdtemp(join(tmpdir(), 'checksum-'))
  try {
    await writeFile(join(folder, 'abc'), 'abc')
    assert.equal(sha256('abc'), 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')
    assert.equal(await sha256File(join(folder, 'abc')), sha256('abc'))
  } finally {
    await rm(folder, { recursive: true })
  }
})

test('runPool runs every item once, within its limit', async () => {
  let running = 0
  let most = 0
  const seen = []
  await runPool([0, 1, 2, 3, 4, 5, 6], 3, async (item, index) => {
    running += 1
    most = Math.max(most, running)
    await new Promise((resolve) => setTimeout(resolve, 2))
    seen.push([item, index])
    running -= 1
  })
  assert.equal(most, 3)
  assert.deepEqual(seen.sort(), [0, 1, 2, 3, 4, 5, 6].map((item) => [item, item]))
  await assert.rejects(runPool([1], 1, async () => Promise.reject(new Error('no'))), /no/)
})

test('prettyBytes and countPositions', () => {
  assert.deepEqual([12, 3482, 5_945_426].map(prettyBytes), ['12 B', '3.4 KB', '5.67 MB'])
  const ring = [[0, 0], [1, 0], [1, 1], [0, 0]]
  assert.equal(countPositions({ type: 'Polygon', coordinates: [ring, ring] }), 8)
  assert.equal(countPositions({ type: 'MultiPolygon', coordinates: [[ring], [ring, ring]] }), 12)
  assert.equal(countPositions(null), 0)
})
