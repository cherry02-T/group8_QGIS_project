# Thyolo SiteFinder

Web GIS decision-support application for evaluating **Hospital**, **Tea**, and **Housing** site suitability across **Thyolo District, Malawi** on a 250 m spatial grid (`EPSG:32736` for spatial analysis and `EPSG:4326` for map/saved site coordinates).

## Project Structure

- `backend/app.py` — Flask server and REST API (`/api/meta`, `/api/layer/<name>`, `/api/suitability/<use_type>`, `/api/suitable-area/<use_type>`, `/api/houses-at-risk`, `/api/inspect/<use_type>`, `/api/sites`).
- `backend/db.py` — PostgreSQL / PostGIS connection helper (`connect()`, `get_password()`).
- `backend/database/01_schema.sql` — Creates `raw` and `extra` schemas, base layers (`boundary`, `rivers`, `roads`, `facilities`, `houses`, `tea_estates`), `analysis_grid` (`cell_id` primary key), and `proposed_sites`.
- `backend/database/02_load_and_grid.sql` — Transforms `raw` QGIS layers into `EPSG:32736`, classifies health facilities (`category = 'health'`), builds the 250 m grid, and computes distances, house counts (`houses_in`, `houses_1km`), and tea estate overlap (`in_tea`).
- `backend/database/03_terrain.sql` — Populates `elev_m` and `slope_deg` on `analysis_grid` from `raw.grid_terrain` (QGIS zonal statistics).
- `backend/database/04_functions.sql` — PostgreSQL suitability scoring functions (`score_hospital`, `score_tea`, `score_housing`).
- `backend/database/setup_db.py` — CLI helper to run `schema`, `load`, `terrain`, `functions`, `all`, or `check`.
- `frontend/templates/index.html` — Leaflet map UI for running suitability modes, adjusting criteria, inspecting grid cells, viewing top 5 spaced sites, and saving/removing proposed sites.
- `requirements.txt` — Python dependencies (`Flask`, `psycopg2-binary`).

## Setup & Usage

1. **Create a virtual environment and install dependencies**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt