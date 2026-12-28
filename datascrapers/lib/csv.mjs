/**
 * CSV text as rows of fields: quoted fields may hold commas, line breaks and doubled quotes; lines end in LF, CRLF
 * or CR; a leading byte order mark and lines with nothing on them are left out.
 *
 * `strict` throws when the text ends inside a quoted field, which is what a download cut short looks like.
 */
export function csvRows(text, { strict = false } = {}) {
  const rows = []
  let row = []
  let field = ''
  let quoted = false
  const endRow = () => {
    row.push(field)
    if (row.length > 1 || field !== '') rows.push(row)
    row = []
    field = ''
  }
  for (let index = text.charCodeAt(0) === 0xfeff ? 1 : 0; index < text.length; index += 1) {
    const character = text[index]
    if (quoted) {
      if (character !== '"') field += character
      else if (text[index + 1] === '"') {
        field += '"'
        index += 1
      } else quoted = false
    } else if (character === '"') quoted = true
    else if (character === ',') {
      row.push(field)
      field = ''
    } else if (character === '\n' || character === '\r') {
      if (character === '\r' && text[index + 1] === '\n') index += 1
      endRow()
    } else field += character
  }
  if (quoted && strict) throw new Error('CSV ends inside a quoted field')
  if (field !== '' || row.length) endRow()
  return rows
}

/**
 * CSV text as one object per row, by the header's trimmed names. A missing field is `''`; a row whose fields are all
 * empty is left out. `trim` also trims every value.
 */
export function parseCsv(text, { trim = false } = {}) {
  const [headers = [], ...rows] = csvRows(text)
  const names = headers.map((header) => header.trim())
  return rows
    .filter((values) => values.some(Boolean))
    .map((values) =>
      Object.fromEntries(names.map((name, index) => [name, trim ? (values[index] ?? '').trim() : (values[index] ?? '')])),
    )
}

/** The fields of one line, for a file too large to hold whole. No field may contain a line break. */
export function splitCsvLine(line) {
  if (!line.includes('"')) return line.split(',')
  return csvRows(line)[0] ?? ['']
}
