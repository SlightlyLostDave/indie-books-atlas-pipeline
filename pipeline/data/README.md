# pipeline/data

Static data bundled with the pipeline. Nothing here is downloaded at runtime.

## ca_provinces.geojson

Boundaries for Canada's 13 provinces and territories, used by
`pipeline.utils.provinces.province_from_coordinates` to derive a store's province from its
coordinates when OSM and Wikidata don't tag one.

- **Source:** [Natural Earth](https://www.naturalearthdata.com/) 10m admin-1
  states/provinces (`ne_10m_admin_1_states_provinces.geojson`). Public domain.
- **Processing:** filtered to `iso_a2 == "CA"`; properties reduced to `{"code": "<postal>"}`
  (e.g. `ON`); every geometry stored as a MultiPolygon; coordinates rounded to 4 decimals
  (~11 m).
- **Accuracy:** coastlines are generalized at 1:10m, so waterfront points can fall just
  offshore. The lookup accepts the nearest province boundary within 10 km when no polygon
  contains the point.

Regenerate with:

```bash
python tools/build_province_boundaries.py
```
