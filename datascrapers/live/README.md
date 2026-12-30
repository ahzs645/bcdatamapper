# On-demand public data

`livePaths` lists file names below PGMaps' data directory. `readLiveFile(name, { fetch, signal })` returns the same bytes format as the scraper for one named file. It has no file writes or CLI startup. The city layers, road centre lines, heat and shade sources, Prince George child care locations and snow observation files share source definitions with their respective builders. The existing power reader in `../bc/power/sources.mjs` returns GeoJSON objects for its eight named queries.

The caller supplies the network transport and a cancellation signal. Queries have a 20 second deadline, 96 requests and 64 MiB total. A read never supplies credentials or follows redirects. ArcGIS pages must satisfy the server count. The desktop caller checks the file against its saved schema and handles fallback.

Only register a public, independently replaceable file with a reproducible transformation. Keep any restricted data, keys, command-line builders, cross-file joins and topology work out of this module. Add tests for the published shape, incomplete results and cancellation. Run `node --test datascrapers/live/sources.test.mjs datascrapers/lib/arcgis-layer.test.mjs datascrapers/bc/power/sources.test.mjs`.
