# Weather Studio replays

Fixed archives behind the replay scenes of PGMaps' `/dev/weather-studio`,
published at `/data/weather-replays/` (docs/pages-site.md). Each is one past
event, already compressed. The live app loads a file when its scene opens.

They are not refreshed. PGMaps holds the code that builds them
(`scripts/weather-studio`, which writes here through its
`vendor/bcdatamapper` submodule), the readers, and a manifest beside each
reader. A rebuilt file that a reader cannot decode breaks the live page, so give
a new layout a new file name and keep the old one until PGMaps' `main` has
stopped asking for it.

| File | Event | Source |
| --- | --- | --- |
| `gfs-pacific-20241119.bin.gz` | Pacific cyclone, from 19 Nov 2024 | NOAA GFS |
| `ivt-pacific-20241119.bin.gz` | The same run's vapour transport | NOAA GFS, computed by PGMaps |
| `era5-pacific-1990-2019.json.gz` | Mean sea-level pressure on the same dates | ERA5 via WeatherBench 2 (Copernicus licence) |
| `pacific-clouds.bin`, `pacific-wind-profile.json.gz` | The same cyclone's cloud tops and winds aloft | NOAA GOES-18, GFS |
| `gfs-milton-20241008.json.gz` | Hurricane Milton, forecast of 8 Oct 2024 | NOAA GFS |
| `milton-radar.bin`, `milton-clouds.bin`, `milton-wind-profile.json.gz` | Milton over Tampa Bay, 9 Oct 2024 | NOAA NEXRAD KTBW, GOES-16, GFS |
| `el-reno.bin` | El Reno supercell, 31 May 2013 | NOAA NEXRAD KTLX |
| `fraser.bin` | Fraser Valley rain, 15 Nov 2021 | NOAA MRMS |
| `fraser-dem.bin`, `milton-dem.bin` | Terrain under both radar replays | NOAA ETOPO 2022 |
| `hrdps-interior.bin.gz` | Prince George humidity, 29 Dec 2026 | ECCC HRDPS |
| `gem-bc-20261229.json.gz`, `cams-bc-20261229.json.gz` | BC wind and PM2.5, 29 Dec 2026 | ECCC GEM and Copernicus CAMS via Open-Meteo (CC BY 4.0) |

Canadian radar data in the Fraser Valley replay was provided courtesy of
Environment Canada. Contains modified Copernicus Climate Change Service
information 2024 and Copernicus Atmosphere Monitoring Service information 2026;
neither the European Commission nor ECMWF is responsible for any use of it.
ECCC data: Data Server End-use Licence of Environment and Climate Change
Canada. Full credits: PGMaps `docs/weather-studio.md`.
