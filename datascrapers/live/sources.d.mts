export const livePaths: readonly string[]
export function readLiveFile(
  path: string,
  options?: { signal?: AbortSignal; fetch?: typeof fetch },
): Promise<Uint8Array>
export function boundedReader(
  fetch: typeof globalThis.fetch,
  signal: AbortSignal,
  limit?: number,
): (url: string) => Promise<Response>
