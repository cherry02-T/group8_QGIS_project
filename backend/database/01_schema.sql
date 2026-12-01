-- Create PostGIS extension, schemas, base spatial tables (EPSG:32736),
-- 250 m analysis_grid, and saved proposed_sites (EPSG:4326) for Thyolo SiteFinder.

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS extra;

CREATE TABLE IF NOT EXISTS public.boundary (
  id serial PRIMARY KEY,
  geom geometry(MultiPolygon, 32736) NOT NULL
);

CREATE TABLE IF NOT EXISTS public.rivers (
  id serial PRIMARY KEY,
  name text,
  geom geometry(MultiLineString, 32736) NOT NULL
);

CREATE TABLE IF NOT EXISTS public.roads (
  id serial PRIMARY KEY,
  name text,
  road_class text,
  geom geometry(MultiLineString, 32736) NOT NULL
);

CREATE TABLE IF NOT EXISTS public.facilities (
  id serial PRIMARY KEY,
  name text,
  category text NOT NULL DEFAULT 'other',
  geom geometry(Point, 32736) NOT NULL
);

CREATE TABLE IF NOT EXISTS public.houses (
  id serial PRIMARY KEY,
  river_dist_m double precision,
  geom geometry(Geometry, 32736) NOT NULL
);

CREATE TABLE IF NOT EXISTS public.tea_estates (
  id serial PRIMARY KEY,
  name text,
  geom geometry(MultiPolygon, 32736) NOT NULL
);

CREATE TABLE IF NOT EXISTS public.analysis_grid (
  cell_id serial PRIMARY KEY,
  geom geometry(Polygon, 32736) NOT NULL,
  centroid geometry(Point, 32736),
  elev_m double precision,
  slope_deg double precision,
  river_dist_m double precision,
  road_dist_m double precision,
  health_dist_m double precision,
  houses_in bigint DEFAULT 0,
  houses_1km bigint DEFAULT 0,
  in_tea boolean DEFAULT false
);

CREATE TABLE IF NOT EXISTS public.proposed_sites (
  id serial PRIMARY KEY,
  name text NOT NULL,
  use_type text NOT NULL,
  score double precision DEFAULT 0,
  geom geometry(Point, 4326) NOT NULL,
  created_at timestamptz DEFAULT now()
);