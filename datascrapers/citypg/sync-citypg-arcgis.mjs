import { syncArcgisDatasets } from '../lib/arcgis-layer.mjs'

import { cityLayers } from './sources.mjs'

syncArcgisDatasets(cityLayers).catch((err) => {
  console.error(err)
  process.exit(1)
})
