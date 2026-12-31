import { createHash } from 'node:crypto'
import { createReadStream } from 'node:fs'

/** The SHA-256 of bytes or text, in hexadecimal. */
export const sha256 = (contents) => createHash('sha256').update(contents).digest('hex')

/** The SHA-256 of a file, read in pieces so its size does not matter. */
export async function sha256File(path) {
  const hash = createHash('sha256')
  for await (const chunk of createReadStream(path)) hash.update(chunk)
  return hash.digest('hex')
}
