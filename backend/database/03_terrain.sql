-- Populate elevation (m) and slope (deg) on the 250 m analysis_grid
-- from QGIS zonal statistics exported into raw.grid_terrain.

DO $$
DECLARE
  has_cell_id boolean;
  elev_col text;
  slope_col text;
  j jsonb;
BEGIN
  IF to_regclass('raw.grid_terrain') IS NULL THEN
    RAISE NOTICE 'raw.grid_terrain does not exist; skipping terrain update.';
    RETURN;
  END IF;

  SELECT to_jsonb(r) INTO j FROM raw.grid_terrain r LIMIT 1;
  IF j IS NULL THEN
    RAISE NOTICE 'raw.grid_terrain is empty; skipping terrain update.';
    RETURN;
  END IF;

  SELECT EXISTS (
    SELECT 1 FROM jsonb_object_keys(j) k WHERE lower(k) = 'cell_id'
  ) INTO has_cell_id;

  SELECT k INTO elev_col
  FROM jsonb_object_keys(j) k
  WHERE lower(k) IN ('elev_mean', 'elev_m', 'elevation', 'dem_mean', 'elevmean', 'z_mean')
     OR lower(k) LIKE '%elev%'
  ORDER BY CASE WHEN lower(k) = 'elev_mean' THEN 0 ELSE 1 END
  LIMIT 1;

  SELECT k INTO slope_col
  FROM jsonb_object_keys(j) k
  WHERE lower(k) IN ('slope_mean', 'slope_deg', 'slope', 'slp_mean', 'slopemean')
     OR lower(k) LIKE '%slope%'
  ORDER BY CASE WHEN lower(k) = 'slope_mean' THEN 0 ELSE 1 END
  LIMIT 1;

  IF elev_col IS NULL AND slope_col IS NULL THEN
    RAISE NOTICE 'No elevation or slope columns found in raw.grid_terrain: %', j;
    RETURN;
  END IF;

  IF has_cell_id THEN
    EXECUTE format(
      'UPDATE public.analysis_grid g SET
         elev_m = COALESCE(%s, g.elev_m),
         slope_deg = COALESCE(%s, g.slope_deg)
       FROM raw.grid_terrain t
       WHERE t.cell_id IS NOT NULL AND t.cell_id::bigint = g.cell_id',
      CASE WHEN elev_col IS NOT NULL THEN format('NULLIF(to_jsonb(t)->>%L, '''')::double precision', elev_col) ELSE 'NULL' END,
      CASE WHEN slope_col IS NOT NULL THEN format('NULLIF(to_jsonb(t)->>%L, '''')::double precision', slope_col) ELSE 'NULL' END
    );
  ELSE
    EXECUTE format(
      'UPDATE public.analysis_grid g SET
         elev_m = COALESCE(%s, g.elev_m),
         slope_deg = COALESCE(%s, g.slope_deg)
       FROM raw.grid_terrain t
       WHERE t.geom IS NOT NULL
         AND ST_Intersects(ST_MakeValid(ST_Transform(ST_Force2D(t.geom), 32736)), g.centroid)',
      CASE WHEN elev_col IS NOT NULL THEN format('NULLIF(to_jsonb(t)->>%L, '''')::double precision', elev_col) ELSE 'NULL' END,
      CASE WHEN slope_col IS NOT NULL THEN format('NULLIF(to_jsonb(t)->>%L, '''')::double precision', slope_col) ELSE 'NULL' END
    );
  END IF;

  ANALYZE public.analysis_grid;
END $$;
