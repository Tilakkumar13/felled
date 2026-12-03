# Felled

Felled shows where tropical forest is being cut down right now, from daily satellite alerts, and names the protected areas and Indigenous lands where it happens. Next to the satellite evidence it lists investigations by journalists and NGOs into illegal clearing in the same places.

**Live:** https://tilakkumar13.github.io/felled/

## What it does

- Click anywhere on the map, or search a place, and Felled reads the high-confidence deforestation alerts for that area, measures every fresh clearing at about 10 m, and checks each one against the World Database on Protected Areas and LandMark's map of Indigenous and community lands.
- Each clearing gets a before and after view from the newest cloud-free Sentinel-2 images, how it grew over the time window, how much of it was forest on 31 Dec 2020 (the EU Deforestation Regulation cut-off), and reporting that names the place.
- Everything can be exported: GeoJSON, CSV, share links and a ready-to-post image.

## How it stays fresh

A GitHub Action runs every day:

- `pipeline/leads.py` collects investigations from the public feeds of investigative newsrooms and NGOs and keeps stories about forests and illegality (`leads.json`).
- `pipeline/hotspots.py` precomputes the hotspot map and the biggest fresh clearings from the same alerts the site reads, so the start screen opens instantly (`hotspots.json`).

Both use the Python standard library only.

## Data and sources

- Integrated deforestation alerts (GLAD-L, GLAD-S2, RADD), Global Forest Watch, World Resources Institute
- Hansen et al. (2016), Environmental Research Letters 11, 034008; Reiche et al. (2021), Environmental Research Letters 16, 024005
- Protected areas: UNEP-WCMC and IUCN, WDPA. Indigenous and community lands: LandMark
- EU forest cover 2020: Bourgoin et al. (2026), EC JRC, doi:10.2905/JRC.3KATEH8
- Imagery: Copernicus Sentinel-2 via Element 84 Earth Search; Sentinel-2 cloudless 2020 by EOX IT Services GmbH (CC BY-NC-SA 4.0); Esri World Imagery
- Context figures: MapBiomas RAD2025; Forest Trends (2021), Illicit Harvest, Complicit Goods
- Place names: OpenStreetMap contributors via Nominatim

An alert shows that trees disappeared, not why or who cleared them. Felled is a lead for further reporting, not proof of a crime.

Built by [Tilak Kumar S H](https://tilakkumar13.github.io).
