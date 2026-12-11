# Latvia rail data for MoveView

Latvia rail graph, version 2, for `il4real/moveview-rail-data`.

Contains information from OpenStreetMap, which is made available here under the Open Database License (ODbL). © OpenStreetMap contributors. [OpenStreetMap attribution](https://www.openstreetmap.org/copyright) · [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).

## Geofabrik inputs

- `latvia-261206.osm.pbf`. OSM data timestamp 2026-12-06 21:21:20 UTC. SHA-256 `4ff6bb1587034c7d62ce850a23806614551188815f53aecb5784226c90323df9`. [Geofabrik extract](https://download.geofabrik.de/europe/latvia-261206.osm.pbf).
- `latvia.poly` is included in this archive. Geofabrik HTTP Last-Modified was 2026-12-04 01:56:12 UTC. SHA-256 `bb72540002e4818f7562512bda0e7629d5c7668205e0d005fe1685baf175b712`, verified on 2026-12-11. [Geofabrik polygon source](https://download.geofabrik.de/europe/latvia.poly).

## Build and verify

Use Python 3.11.9 and `osmium==4.3.2`. Download the extract into the archive directory and run these commands from that directory in PowerShell. The build uses the included `latvia.poly`.

```powershell
python -m pip install osmium==4.3.2
python -B -X utf8 build-rail-package.py `
  latvia-261206.osm.pbf latvia.poly latvia-rail-rebuilt.mvrz `
  --source-sha256 4ff6bb1587034c7d62ce850a23806614551188815f53aecb5784226c90323df9 `
  --coverage-sha256 bb72540002e4818f7562512bda0e7629d5c7668205e0d005fe1685baf175b712
python -c "import gzip, hashlib; print(hashlib.sha256(gzip.open('latvia-rail-rebuilt.mvrz', 'rb').read()).hexdigest())"
```

The SHA-256 of the decompressed version 2 package is `e06b536ab727e21b80130a7638892461b5d36a0ea42b39da53c68bac59aecb1d`. Use this digest to verify a rebuild on any platform.

The SHA-256 of the compressed `latvia-rail.mvrz` shipped in the APK is `330996f7da53989c49cb3e34fac75cee3accbea7cf481432ecfcbc44acd0cb67`. To reproduce this digest, use the classic zlib included with the official Python 3.11.9 build for Windows. Python builds using zlib-ng can produce different gzip bytes with identical decompressed content.
