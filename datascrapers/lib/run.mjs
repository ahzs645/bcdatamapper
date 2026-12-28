/** Waits, between requests to a service that asks for a pause. */
export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

/** Runs `worker(item, index)` on every item, at most `concurrency` at a time. The first failure is thrown. */
export async function runPool(items, concurrency, worker) {
  let next = 0
  const workers = Array.from({ length: concurrency }, async () => {
    while (next < items.length) {
      const index = next
      next += 1
      await worker(items[index], index)
    }
  })
  await Promise.all(workers)
}

/** A file size for a log line: `12 B`, `3.4 KB`, `5.67 MB`. */
export function prettyBytes(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(2)} MB`
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${bytes} B`
}
