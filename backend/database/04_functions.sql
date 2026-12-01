-- Suitability scoring functions for Thyolo SiteFinder (250 m analysis_grid, EPSG:32736)

CREATE OR REPLACE FUNCTION public.score_hospital(
  p_max_road_m double precision DEFAULT 3000,
  p_min_river_m double precision DEFAULT 200,
  p_min_health_m double precision DEFAULT 3000,
  p_max_slope_deg double precision DEFAULT 20
)
RETURNS TABLE (
  cell_id integer,
  eligible boolean,
  score numeric
)
LANGUAGE sql
STABLE
AS $$
  SELECT
    g.cell_id,
    (
      COALESCE(g.road_dist_m, 999999) <= p_max_road_m
      AND COALESCE(g.river_dist_m, 0) >= p_min_river_m
      AND COALESCE(g.health_dist_m, 999999) >= p_min_health_m
      AND COALESCE(g.slope_deg, 999) <= p_max_slope_deg
    ) AS eligible,
    ROUND((
      0.30 * GREATEST(0, 100 - (COALESCE(g.road_dist_m, 99999) / GREATEST(1.0, p_max_road_m) * 100))
      + 0.25 * LEAST(100, GREATEST(0, (COALESCE(g.river_dist_m, 0) / GREATEST(1.0, p_min_river_m)) * 100))
      + 0.20 * LEAST(100, GREATEST(0, (COALESCE(g.health_dist_m, 99999) / GREATEST(1.0, p_min_health_m)) * 100))
      + 0.15 * GREATEST(0, 100 - (COALESCE(g.slope_deg, 90) / GREATEST(1.0, p_max_slope_deg) * 100))
      + 0.10 * LEAST(100, COALESCE(g.houses_1km, 0) / 5.0)
    )::numeric, 2) AS score
  FROM public.analysis_grid g
  WHERE g.geom IS NOT NULL;
$$;

CREATE OR REPLACE FUNCTION public.score_tea(
  p_min_elev_m double precision DEFAULT 600,
  p_max_elev_m double precision DEFAULT 1250,
  p_max_slope_deg double precision DEFAULT 25,
  p_max_road_m double precision DEFAULT 2500,
  p_max_river_m double precision DEFAULT 1500
)
RETURNS TABLE (
  cell_id integer,
  eligible boolean,
  score numeric
)
LANGUAGE sql
STABLE
AS $$
  SELECT
    g.cell_id,
    (
      g.elev_m IS NOT NULL
      AND g.elev_m BETWEEN p_min_elev_m AND p_max_elev_m
      AND COALESCE(g.slope_deg, 999) <= p_max_slope_deg
      AND COALESCE(g.road_dist_m, 999999) <= p_max_road_m
      AND COALESCE(g.river_dist_m, 999999) <= p_max_river_m
    ) AS eligible,
    ROUND((
      0.30 * (
        CASE
          WHEN g.elev_m IS NULL OR g.elev_m < p_min_elev_m OR g.elev_m > p_max_elev_m THEN 0
          ELSE 100 - ABS(g.elev_m - ((p_min_elev_m + p_max_elev_m) / 2.0))
               / GREATEST(1.0, ((p_max_elev_m - p_min_elev_m) / 2.0)) * 40
        END
      )
      + 0.25 * GREATEST(0, 100 - (COALESCE(g.slope_deg, 90) / GREATEST(1.0, p_max_slope_deg) * 100))
      + 0.15 * GREATEST(0, 100 - (COALESCE(g.road_dist_m, 99999) / GREATEST(1.0, p_max_road_m) * 100))
      + 0.15 * GREATEST(0, 100 - (COALESCE(g.river_dist_m, 99999) / GREATEST(1.0, p_max_river_m) * 100))
      + 0.15 * (CASE WHEN COALESCE(g.in_tea, false) THEN 100 ELSE 40 END)
    )::numeric, 2) AS score
  FROM public.analysis_grid g
  WHERE g.geom IS NOT NULL;
$$;

CREATE OR REPLACE FUNCTION public.score_housing(
  p_river_buf double precision DEFAULT 150,
  p_max_slope_deg double precision DEFAULT 18,
  p_max_road_m double precision DEFAULT 2000,
  p_max_health_m double precision DEFAULT 5000
)
RETURNS TABLE (
  cell_id integer,
  eligible boolean,
  score numeric
)
LANGUAGE sql
STABLE
AS $$
  SELECT
    g.cell_id,
    (
      COALESCE(g.river_dist_m, 0) >= p_river_buf
      AND COALESCE(g.slope_deg, 999) <= p_max_slope_deg
      AND COALESCE(g.road_dist_m, 999999) <= p_max_road_m
      AND COALESCE(g.health_dist_m, 999999) <= p_max_health_m
    ) AS eligible,
    ROUND((
      0.30 * LEAST(100, GREATEST(0, (COALESCE(g.river_dist_m, 0) / GREATEST(1.0, p_river_buf * 2.0)) * 100))
      + 0.25 * GREATEST(0, 100 - (COALESCE(g.slope_deg, 90) / GREATEST(1.0, p_max_slope_deg) * 100))
      + 0.25 * GREATEST(0, 100 - (COALESCE(g.road_dist_m, 99999) / GREATEST(1.0, p_max_road_m) * 100))
      + 0.20 * GREATEST(0, 100 - (COALESCE(g.health_dist_m, 99999) / GREATEST(1.0, p_max_health_m) * 100))
    )::numeric, 2) AS score
  FROM public.analysis_grid g
  WHERE g.geom IS NOT NULL;
$$;