import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { syncArcgisDatasets } from '../lib/arcgis-layer.mjs'

const CITYPG_DIR = path.dirname(fileURLToPath(import.meta.url))
const OUTPUT_DIR = path.join(CITYPG_DIR, 'source', 'heat-shade')

const DATASETS = [
  {
    id: 'citypg-trees',
    name: 'CityPG trees',
    url: 'https://services2.arcgis.com/CnkB6jCzAsyli34z/arcgis/rest/services/OpenData_ParkData/FeatureServer/0',
    output: `${OUTPUT_DIR}/citypg_trees.geojson`,
  },
  {
    id: 'citypg-park-open-spaces',
    name: 'CityPG park and open spaces',
    url: 'https://services2.arcgis.com/CnkB6jCzAsyli34z/arcgis/rest/services/OpenData_ParkData/FeatureServer/12',
    output: `${OUTPUT_DIR}/citypg_park_open_spaces.geojson`,
  },
  {
    id: 'citypg-intact-forest',
    name: 'CityPG intact forest',
    url: 'https://services2.arcgis.com/CnkB6jCzAsyli34z/arcgis/rest/services/OpenData_Ecology/FeatureServer/2',
    output: `${OUTPUT_DIR}/citypg_intact_forest.geojson`,
  },
  {
    id: 'citypg-community-forests',
    name: 'CityPG community forests',
    url: 'https://services2.arcgis.com/CnkB6jCzAsyli34z/arcgis/rest/services/OpenData_OCPLanduse/FeatureServer/37',
    output: `${OUTPUT_DIR}/citypg_community_forests.geojson`,
  },
  {
    id: 'citypg-community-facility',
    name: 'CityPG OCP community facility',
    url: 'https://services2.arcgis.com/CnkB6jCzAsyli34z/arcgis/rest/services/OpenData_OCPLanduse/FeatureServer/4',
    output: `${OUTPUT_DIR}/citypg_community_facility.geojson`,
  },
  {
    id: 'citypg-response-facilities',
    name: 'CityPG response facilities',
    url: 'https://services2.arcgis.com/CnkB6jCzAsyli34z/arcgis/rest/services/ResponseFacilities/FeatureServer/0',
    output: `${OUTPUT_DIR}/citypg_response_facilities.geojson`,
  },
]

syncArcgisDatasets(DATASETS).catch((error) => {
  console.error(error)
  process.exit(1)
})
