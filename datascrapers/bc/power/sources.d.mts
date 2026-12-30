export const powerSources: readonly string[]
export function readPowerSource(
  key: string,
  options?: { signal?: AbortSignal; fetch?: typeof fetch },
): Promise<GeoJSON.FeatureCollection>
