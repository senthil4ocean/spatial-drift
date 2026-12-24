# SpatialDrift Roadmap

## Completed
- **Phase 1 & 2:** Weekly RSS harvester (concurrent, 48 feeds, dead feeds pruned & replaced), standalone editorial redesign, modular `docs/index.html` + `docs/css/styles.css` + `docs/js/app.js`, live brand logo & PNG OG image.
- **Phase 3 — Bundle A (Core Standalone Upgrade):** Public Edition Archive browser (`docs/archive/`), RSS 2.0 (`docs/feed.xml`) + JSON Feed 1.1 (`docs/feed.json`), local Bookmarks (`Saved`) with read tracking & Markdown/CSV export, Google News publisher attribution & metaphor exclusions.
- **Phase 3 — Bundle C (Polish & Installability):** PWA (`docs/manifest.json`, `docs/sw.js`, PNG icons), 1200×630 `docs/assets/og-image.png`, and printable digest CSS (`@media print`).

## Deferred (Future Milestone — After Subscriber Growth)
- **Phase 3 — Bundle B (Interactive Geospatial Differentiator):**
  - Extract native `georss:point` / `geo:lat` / `geo:long` coordinates from USGS, GDACS, and Smithsonian GVP feeds in `spatial_drift_rss.py`.
  - Add an interactive **Map View** tab (Leaflet with matching dark/light basemap) plotting weekly seismic, volcanic, and hazard events plus region pins linking back to original sources.
