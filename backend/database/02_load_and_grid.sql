-- Clean the raw QGIS imports into the final public tables (EPSG:32736),
-- classify facilities (ensuring health facilities are recognized), and build the 250 m grid.

TRUNCATE boundary, rivers, roads, facilities, houses, tea_estates, analysis_grid RESTART IDENTITY;

INSERT INTO boundary (geom)
SELECT ST_Multi(ST_Union(ST_MakeValid(ST_Transform(ST_Force2D(geom), 32736))))
FROM raw.boundary
WHERE geom IS NOT NULL;

INSERT INTO rivers (name, geom)
SELECT
  to_jsonb(r)->>'name',
  ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_Transform(ST_Force2D(r.geom), 32736)), 2))
FROM raw.rivers r
WHERE r.geom IS NOT NULL
  AND GeometryType(r.geom) IN ('LINESTRING', 'MULTILINESTRING');

INSERT INTO roads (name, road_class, geom)
SELECT
  to_jsonb(r)->>'name',
  to_jsonb(r)->>'highway',
  ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_Transform(ST_Force2D(r.geom), 32736)), 2))
FROM raw.roads r
WHERE r.geom IS NOT NULL
  AND GeometryType(r.geom) IN ('LINESTRING', 'MULTILINESTRING')
  AND COALESCE(to_jsonb(r)->>'highway', 'road') NOT IN ('footway', 'path', 'steps', 'cycleway', 'proposed');

INSERT INTO facilities (name, category, geom)
SELECT
  COALESCE(NULLIF(TRIM(COALESCE(j->>'name', j->>'field4')), ''), 'Unnamed facility'),
  CASE
    WHEN lower(COALESCE(j->>'facility_type', '')) IN ('health', 'hospital', 'clinic', 'health_centre', 'health_center', 'health_post')
      OR lower(COALESCE(j->>'category', '')) IN ('health', 'hospital', 'clinic', 'health_centre', 'health_center', 'health_post')
      OR lower(COALESCE(j->>'kind', '')) IN ('health', 'hospital', 'clinic', 'health_centre', 'health_center', 'health_post')
      OR lower(COALESCE(j->>'amenity', '')) ~ '(hospital|clinic|doctors|health_post|pharmacy|dispensary)'
      OR lower(COALESCE(j->>'healthcare', '')) ~ '(hospital|clinic|doctor|centre|center|health_post|midwife|nurse)'
      OR lower(COALESCE(j->>'name', '') || ' ' || COALESCE(j->>'field4', '')) ~ '(hospital|clinic|health cent|dispensary|maternity|mission hospital|district hospital|health post)'
    THEN 'health'
    WHEN lower(COALESCE(j->>'amenity', '')) ~ '(school|college|university|kindergarten)'
      OR lower(COALESCE(j->>'name', '')) ~ '(primary school|secondary school|school|college|university)'
    THEN 'school'
    ELSE 'other'
  END,
  ST_PointOnSurface(ST_MakeValid(ST_Transform(ST_Force2D(g), 32736)))
FROM (
  SELECT to_jsonb(r) AS j, r.geom AS g
  FROM raw.facilities r
  WHERE r.geom IS NOT NULL
) t;

INSERT INTO houses (geom)
SELECT ST_MakeValid(ST_Transform(ST_Force2D(geom), 32736))
FROM raw.houses
WHERE geom IS NOT NULL;

DO $$
BEGIN
  IF to_regclass('raw.tea_estates') IS NOT NULL THEN
    INSERT INTO tea_estates (name, geom)
    SELECT
      to_jsonb(r)->>'name',
      ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_Transform(ST_Force2D(r.geom), 32736)), 3))
    FROM raw.tea_estates r
    WHERE r.geom IS NOT NULL
      AND GeometryType(r.geom) IN ('POLYGON', 'MULTIPOLYGON');
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS rivers_gix ON rivers USING gist (geom);
CREATE INDEX IF NOT EXISTS roads_gix ON roads USING gist (geom);
CREATE INDEX IF NOT EXISTS facilities_gix ON facilities USING gist (geom);
CREATE INDEX IF NOT EXISTS houses_gix ON houses USING gist (geom);
CREATE INDEX IF NOT EXISTS tea_gix ON tea_estates USING gist (geom);

ANALYZE rivers;
ANALYZE roads;
ANALYZE facilities;
ANALYZE houses;
ANALYZE tea_estates;

-- 250 m square grid; keep cells whose centre is inside Thyolo
INSERT INTO analysis_grid (geom, centroid)
SELECT g.geom, ST_Centroid(g.geom)
FROM boundary b
CROSS JOIN LATERAL ST_SquareGrid(250, b.geom) AS g
WHERE ST_Intersects(b.geom, ST_Centroid(g.geom));

CREATE INDEX IF NOT EXISTS grid_gix ON analysis_grid USING gist (geom);
CREATE INDEX IF NOT EXISTS grid_cent_gix ON analysis_grid USING gist (centroid);
ANALYZE analysis_grid;

-- Proximity, density, and tea estate overlap on the 250 m grid
UPDATE analysis_grid c SET
  river_dist_m = (
    SELECT ST_Distance(c.centroid, r.geom)
    FROM rivers r
    WHERE r.geom IS NOT NULL
    ORDER BY r.geom <-> c.centroid
    LIMIT 1
  ),
  road_dist_m = (
    SELECT ST_Distance(c.centroid, r.geom)
    FROM roads r
    WHERE r.geom IS NOT NULL
    ORDER BY r.geom <-> c.centroid
    LIMIT 1
  ),
  health_dist_m = (
    SELECT ST_Distance(c.centroid, f.geom)
    FROM facilities f
    WHERE f.geom IS NOT NULL AND f.category = 'health'
    ORDER BY f.geom <-> c.centroid
    LIMIT 1
  ),
  houses_in = (
    SELECT count(*)
    FROM houses h
    WHERE h.geom IS NOT NULL AND ST_Intersects(h.geom, c.geom)
  ),
  houses_1km = (
    SELECT count(*)
    FROM houses h
    WHERE h.geom IS NOT NULL AND ST_DWithin(h.geom, c.centroid, 1000)
  ),
  in_tea = EXISTS (
    SELECT 1
    FROM tea_estates t
    WHERE t.geom IS NOT NULL AND ST_Intersects(t.geom, c.centroid)
  );

UPDATE houses h SET river_dist_m = (
  SELECT ST_Distance(h.geom, r.geom)
  FROM rivers r
  WHERE r.geom IS NOT NULL
  ORDER BY r.geom <-> h.geom
  LIMIT 1
);