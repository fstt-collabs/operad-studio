export type ParsedTable = {
  columns: string[]
  rows: string[][]
  numericColumns: boolean[]
}

const MAX_PARSE_ROWS = 2000
const NUMERIC_CELL = /^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$/

export function isTabularName(name: string): boolean {
  return /\.(csv|tsv|tab)$/i.test(name)
}

function firstLine(text: string): string {
  const end = text.indexOf('\n')
  return end === -1 ? text : text.slice(0, end)
}

function detectDelimiter(text: string, name: string): string {
  const extension = name.split('.').pop()?.toLowerCase()
  if (extension === 'tsv' || extension === 'tab') return '\t'
  const candidates = extension === 'csv' ? [',', ';', '\t', '|'] : [',', '\t', ';', '|']
  const line = firstLine(text)
  let best = candidates[0]
  let bestCount = 0
  for (const delimiter of candidates) {
    let count = 0
    for (const char of line) if (char === delimiter) count += 1
    if (count > bestCount) {
      best = delimiter
      bestCount = count
    }
  }
  return best
}

function parseDelimited(text: string, delimiter: string, maxRows: number): string[][] {
  const rows: string[][] = []
  let row: string[] = []
  let field = ''
  let inQuotes = false
  let index = text.charCodeAt(0) === 0xfeff ? 1 : 0

  for (; index < text.length; index += 1) {
    const char = text[index]
    if (inQuotes) {
      if (char === '"') {
        if (text[index + 1] === '"') {
          field += '"'
          index += 1
        } else {
          inQuotes = false
        }
      } else {
        field += char
      }
      continue
    }
    if (char === '"') {
      inQuotes = true
    } else if (char === delimiter) {
      row.push(field)
      field = ''
    } else if (char === '\n') {
      row.push(field)
      rows.push(row)
      row = []
      field = ''
      if (rows.length >= maxRows) return rows
    } else if (char !== '\r') {
      field += char
    }
  }

  if (field !== '' || row.length > 0) {
    row.push(field)
    rows.push(row)
  }
  return rows.slice(0, maxRows)
}

function columnIsNumeric(rows: string[][], index: number): boolean {
  let seen = 0
  for (const row of rows) {
    const value = (row[index] ?? '').trim()
    if (value === '') continue
    if (!NUMERIC_CELL.test(value)) return false
    seen += 1
    if (seen >= 50) break
  }
  return seen > 0
}

export function parseTable(text: string, name: string): ParsedTable {
  const rows = parseDelimited(text, detectDelimiter(text, name), MAX_PARSE_ROWS)
  if (rows.length === 0) return { columns: [], rows: [], numericColumns: [] }

  const [header, ...data] = rows
  let columnCount = header.length
  for (const row of data) if (row.length > columnCount) columnCount = row.length

  const columns = Array.from({ length: columnCount }, (_, index) => header[index] ?? '')
  const body = data.map((row) => Array.from({ length: columnCount }, (_, index) => row[index] ?? ''))
  const numericColumns = columns.map((_, index) => columnIsNumeric(body, index))
  return { columns, rows: body, numericColumns }
}
