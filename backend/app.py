import getpass
import os
from flask import Flask, jsonify, render_template, request
from psycopg2 import sql

try:
    from backend.db import connect
except ImportError:
    from db import connect


BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "frontend", "templates"),
    static_folder=os.path.join(BASE_DIR, "frontend", "static"),
)

LAYERS = {
    "boundary": ("public", "boundary", "geom", None),
    "rivers": ("public", "rivers", "geom", None),
    "roads": ("public", "roads", "geom", None),
    "facilities": ("public", "facilities", "geom", None),
    "tea_estates": ("public", "tea_estates", "geom", None),
    "houses": ("public", "houses", "geom", None),
}

PARAMS = {
    "hospital": [
        {"name": "max_road_m", "label": "Road exclusion buffer (m)", "min": 0, "max": 10000, "step": 250, "value": 0},
        {"name": "min_river_m", "label": "River exclusion buffer (m)", "min": 0, "max": 1000, "step": 25, "value": 0},
        {"name": "min_health_m", "label": "Health facility exclusion buffer (m)", "min": 0, "max": 15000, "step": 500, "value": 0},
        {"name": "max_slope_deg", "label": "Max slope (deg, -1 = off)", "min": -1, "max": 45, "step": 1, "value": 0},
        {"name": "tea_buf_m", "label": "Tea estate exclusion buffer (m)", "min": 0, "max": 5000, "step": 100, "value": 0},
    ],
    "tea": [
        {"name": "min_elev_m", "label": "Min elevation (m)", "min": 0, "max": 1400, "step": 25, "value": 0},
        {"name": "max_elev_m", "label": "Max elevation (m)", "min": 0, "max": 1500, "step": 25, "value": 0},
        {"name": "max_slope_deg", "label": "Max slope (deg, -1 = off)", "min": -1, "max": 45, "step": 1, "value": 0},
        {"name": "max_road_m", "label": "Road exclusion buffer (m)", "min": 0, "max": 10000, "step": 250, "value": 0},
        {"name": "max_river_m", "label": "River exclusion buffer (m)", "min": 0, "max": 5000, "step": 100, "value": 0},
        {"name": "tea_buf_m", "label": "Tea estate exclusion buffer (m)", "min": 0, "max": 5000, "step": 100, "value": 0},
    ],
    "housing": [
        {"name": "river_buf", "label": "River buffer / setback (m)", "min": 0, "max": 1000, "step": 25, "value": 0},
        {"name": "max_slope_deg", "label": "Max slope (deg, -1 = off)", "min": -1, "max": 45, "step": 1, "value": 0},
        {"name": "max_road_m", "label": "Max road distance (m)", "min": 0, "max": 10000, "step": 250, "value": 0},
        {"name": "max_health_m", "label": "Max distance to health facility (m)", "min": 0, "max": 20000, "step": 500, "value": 0},
        {"name": "tea_buf_m", "label": "Tea estate exclusion buffer (m)", "min": 0, "max": 5000, "step": 100, "value": 0},
    ],
}


def get_num(args, name, default, lo=None, hi=None):
    raw = args.get(name)
    val = float(default) if (raw is None or raw == "") else float(raw)
    if lo is not None:
        val = max(float(lo), val)
    if hi is not None:
        val = min(float(hi), val)
    return val


def parse_params(use_type, args):
    cfg = {}
    for item in PARAMS[use_type]:
        cfg[item["name"]] = get_num(args, item["name"], item["value"])
    cfg["min_score"] = get_num(args, "min_score", 0)
    return cfg


def slope_sql_parts(slope_val):
    if slope_val < 0:
        return None, sql.SQL("100.0")
    elig_part = sql.SQL("COALESCE(slope_deg, 999) <= {}").format(sql.Literal(slope_val))
    score_part = sql.SQL("GREATEST(0, 100 - (COALESCE(slope_deg, 90) / GREATEST(1.0, {}) * 100))").format(sql.Literal(slope_val))
    return elig_part, score_part


def score_sql_expr(use_type, cfg):
    if use_type == "hospital":
        road_val = max(0.0, float(cfg["max_road_m"]))
        river_val = max(0.0, float(cfg["min_river_m"]))
        health_val = max(0.0, float(cfg["min_health_m"]))
        slope_val = float(cfg["max_slope_deg"])
        tea_val = max(0.0, float(cfg.get("tea_buf_m", 0.0)))

        road_s = (
            sql.SQL("100.0")
            if road_val <= 0
            else sql.SQL("LEAST(100, GREATEST(0, (COALESCE(road_dist_m, 0) / GREATEST(1.0, {})) * 100))").format(sql.Literal(road_val))
        )
        river_s = (
            sql.SQL("100.0")
            if river_val <= 0
            else sql.SQL("LEAST(100, GREATEST(0, (COALESCE(river_dist_m, 0) / GREATEST(1.0, {})) * 100))").format(sql.Literal(river_val))
        )
        health_s = (
            sql.SQL("100.0")
            if health_val <= 0
            else sql.SQL("LEAST(100, GREATEST(0, (COALESCE(health_dist_m, 0) / GREATEST(1.0, {})) * 100))").format(sql.Literal(health_val))
        )
        slope_elig, slope_s = slope_sql_parts(slope_val)
        tea_s = (
            sql.SQL("100.0")
            if tea_val <= 0
            else sql.SQL("CASE WHEN COALESCE(in_tea, false) THEN 0.0 ELSE 100.0 END")
        )
        houses_s = sql.SQL("LEAST(100, COALESCE(houses_1km, 0) / 5.0)")

        elig_parts = [sql.SQL("TRUE")]
        if slope_elig is not None:
            elig_parts.append(slope_elig)
        if road_val > 0:
            elig_parts.append(
                sql.SQL(
                    "COALESCE(road_dist_m, 999999) >= {} AND NOT EXISTS ("
                    "SELECT 1 FROM public.roads r WHERE r.geom IS NOT NULL AND ST_DWithin(r.geom, public.analysis_grid.geom, {})"
                    ")"
                ).format(sql.Literal(road_val), sql.Literal(road_val))
            )
        if river_val > 0:
            elig_parts.append(
                sql.SQL(
                    "COALESCE(river_dist_m, 0) >= {} AND NOT EXISTS ("
                    "SELECT 1 FROM public.rivers rv WHERE rv.geom IS NOT NULL AND ST_DWithin(rv.geom, public.analysis_grid.geom, {})"
                    ")"
                ).format(sql.Literal(river_val), sql.Literal(river_val))
            )
        if health_val > 0:
            elig_parts.append(sql.SQL("COALESCE(health_dist_m, 999999) >= {}").format(sql.Literal(health_val)))
        if tea_val > 0:
            elig_parts.append(
                sql.SQL(
                    "NOT COALESCE(in_tea, false) AND NOT EXISTS ("
                    "SELECT 1 FROM public.tea_estates t WHERE t.geom IS NOT NULL AND ST_DWithin(t.geom, public.analysis_grid.geom, {})"
                    ")"
                ).format(sql.Literal(tea_val))
            )

        elig = sql.SQL(" AND ").join(elig_parts)
        score = sql.SQL("ROUND((0.25 * ({}) + 0.25 * ({}) + 0.20 * ({}) + 0.15 * ({}) + 0.10 * ({}) + 0.05 * ({}))::numeric, 2)").format(
            road_s, river_s, health_s, slope_s, houses_s, tea_s
        )
        return elig, score

    if use_type == "tea":
        min_e = float(cfg["min_elev_m"])
        max_e = float(cfg["max_elev_m"])
        slope_val = float(cfg["max_slope_deg"])
        road_excl = max(0.0, float(cfg["max_road_m"]))
        river_excl = max(0.0, float(cfg["max_river_m"]))
        tea_val = max(0.0, float(cfg.get("tea_buf_m", 0.0)))

        if min_e <= 0 and max_e <= 0:
            elev_s = sql.SQL("100.0")
        else:
            elev_s = sql.SQL(
                "CASE WHEN elev_m IS NULL THEN 0 "
                "WHEN elev_m < {} OR elev_m > {} THEN 0 "
                "ELSE 100 - ABS(elev_m - (({} + {}) / 2.0)) / GREATEST(1.0, ABS(({} - {}) / 2.0)) * 40 END"
            ).format(
                sql.Literal(min_e),
                sql.Literal(max_e),
                sql.Literal(min_e),
                sql.Literal(max_e),
                sql.Literal(max_e),
                sql.Literal(min_e),
            )
        slope_elig, slope_s = slope_sql_parts(slope_val)
        road_s = (
            sql.SQL("100.0")
            if road_excl <= 0
            else sql.SQL("LEAST(100, GREATEST(0, (COALESCE(road_dist_m, 0) / GREATEST(1.0, {})) * 100))").format(sql.Literal(road_excl))
        )
        river_s = (
            sql.SQL("100.0")
            if river_excl <= 0
            else sql.SQL("LEAST(100, GREATEST(0, (COALESCE(river_dist_m, 0) / GREATEST(1.0, {})) * 100))").format(sql.Literal(river_excl))
        )
        tea_s = (
            sql.SQL("100.0")
            if tea_val <= 0
            else sql.SQL("CASE WHEN COALESCE(in_tea, false) THEN 0.0 ELSE 100.0 END")
        )

        elig_parts = [sql.SQL("TRUE")]
        if slope_elig is not None:
            elig_parts.append(slope_elig)
        if not (min_e <= 0 and max_e <= 0):
            elig_parts.append(sql.SQL("COALESCE(elev_m, -999999) BETWEEN {} AND {}").format(sql.Literal(min_e), sql.Literal(max_e)))
        if road_excl > 0:
            elig_parts.append(
                sql.SQL(
                    "COALESCE(road_dist_m, 999999) >= {} AND NOT EXISTS ("
                    "SELECT 1 FROM public.roads r WHERE r.geom IS NOT NULL AND ST_DWithin(r.geom, public.analysis_grid.geom, {})"
                    ")"
                ).format(sql.Literal(road_excl), sql.Literal(road_excl))
            )
        if river_excl > 0:
            elig_parts.append(
                sql.SQL(
                    "COALESCE(river_dist_m, 999999) >= {} AND NOT EXISTS ("
                    "SELECT 1 FROM public.rivers rv WHERE rv.geom IS NOT NULL AND ST_DWithin(rv.geom, public.analysis_grid.geom, {})"
                    ")"
                ).format(sql.Literal(river_excl), sql.Literal(river_excl))
            )
        if tea_val > 0:
            elig_parts.append(
                sql.SQL(
                    "NOT COALESCE(in_tea, false) AND NOT EXISTS ("
                    "SELECT 1 FROM public.tea_estates t WHERE t.geom IS NOT NULL AND ST_DWithin(t.geom, public.analysis_grid.geom, {})"
                    ")"
                ).format(sql.Literal(tea_val))
            )

        elig = sql.SQL(" AND ").join(elig_parts)
        score = sql.SQL("ROUND((0.30 * ({}) + 0.25 * ({}) + 0.15 * ({}) + 0.15 * ({}) + 0.15 * ({}))::numeric, 2)").format(
            elev_s, slope_s, road_s, river_s, tea_s
        )
        return elig, score

    river_val = max(0.0, float(cfg["river_buf"]))
    slope_val = float(cfg["max_slope_deg"])
    road_val = max(0.0, float(cfg["max_road_m"]))
    health_val = max(0.0, float(cfg["max_health_m"]))
    tea_val = max(0.0, float(cfg.get("tea_buf_m", 0.0)))

    river_s = (
        sql.SQL("100.0")
        if river_val <= 0
        else sql.SQL("LEAST(100, GREATEST(0, (COALESCE(river_dist_m, 0) / GREATEST(1.0, {} * 2.0)) * 100))").format(sql.Literal(river_val))
    )
    slope_elig, slope_s = slope_sql_parts(slope_val)
    road_s = (
        sql.SQL("100.0")
        if road_val <= 0
        else sql.SQL("GREATEST(0, 100 - (COALESCE(road_dist_m, 99999) / GREATEST(1.0, {}) * 100))").format(sql.Literal(road_val))
    )
    health_s = (
        sql.SQL("100.0")
        if health_val <= 0
        else sql.SQL("GREATEST(0, 100 - (COALESCE(health_dist_m, 99999) / GREATEST(1.0, {}) * 100))").format(sql.Literal(health_val))
    )
    tea_s = (
        sql.SQL("100.0")
        if tea_val <= 0
        else sql.SQL("CASE WHEN COALESCE(in_tea, false) THEN 0.0 ELSE 100.0 END")
    )

    elig_parts = [sql.SQL("TRUE")]
    if slope_elig is not None:
        elig_parts.append(slope_elig)
    if river_val > 0:
        elig_parts.append(sql.SQL("COALESCE(river_dist_m, 0) >= {}").format(sql.Literal(river_val)))
    if road_val > 0:
        elig_parts.append(sql.SQL("COALESCE(road_dist_m, 999999) <= {}").format(sql.Literal(road_val)))
    if health_val > 0:
        elig_parts.append(sql.SQL("COALESCE(health_dist_m, 999999) <= {}").format(sql.Literal(health_val)))
    if tea_val > 0:
        elig_parts.append(
            sql.SQL(
                "NOT COALESCE(in_tea, false) AND NOT EXISTS ("
                "SELECT 1 FROM public.tea_estates t WHERE t.geom IS NOT NULL AND ST_DWithin(t.geom, public.analysis_grid.geom, {})"
                ")"
            ).format(sql.Literal(tea_val))
        )

    elig = sql.SQL(" AND ").join(elig_parts)
    score = sql.SQL("ROUND((0.28 * ({}) + 0.24 * ({}) + 0.24 * ({}) + 0.16 * ({}) + 0.08 * ({}))::numeric, 2)").format(
        river_s, slope_s, road_s, health_s, tea_s
    )
    return elig, score


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/meta")
def meta():
    try:
        with connect(dict_cursor=True) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM public.houses)::bigint AS houses,
                    (SELECT COUNT(*) FROM public.facilities WHERE category = 'health')::bigint AS health,
                    (SELECT COUNT(*) FROM public.analysis_grid)::bigint AS cells
                """
            )
            counts = cur.fetchone()
        return jsonify({"counts": counts, "params": PARAMS})
    except Exception as exc:
        return jsonify({"error": str(exc), "params": PARAMS}), 200


@app.get("/api/layer/<name>")
def layer(name):
    if name not in LAYERS:
        return jsonify({"error": "Unknown layer"}), 404
    schema, table, geom_col, limit_rows = LAYERS[name]
    try:
        with connect() as conn, conn.cursor() as cur:
            if name == "facilities":
                q = sql.SQL(
                    """
                    SELECT json_build_object(
                        'type', 'FeatureCollection',
                        'features', COALESCE(json_agg(feat), '[]'::json)
                    )
                    FROM (
                        SELECT json_build_object(
                            'type', 'Feature',
                            'geometry', ST_AsGeoJSON(ST_Transform({g}, 4326))::json,
                            'properties', json_build_object(
                                'name', COALESCE(name, 'Facility'),
                                'kind', COALESCE(category, 'other')
                            )
                        ) AS feat
                        FROM {s}.{t}
                        WHERE {g} IS NOT NULL
                    ) sub
                    """
                ).format(s=sql.Identifier(schema), t=sql.Identifier(table), g=sql.Identifier(geom_col))
            else:
                limit_sql = sql.SQL(" LIMIT {}").format(sql.Literal(limit_rows)) if limit_rows else sql.SQL("")
                order_sql = (
                    sql.SQL(" ORDER BY md5(id::text)")
                    if name == "houses" and limit_rows
                    else sql.SQL("")
                )
                q = sql.SQL(
                    """
                    SELECT json_build_object(
                        'type', 'FeatureCollection',
                        'features', COALESCE(json_agg(feat), '[]'::json)
                    )
                    FROM (
                        SELECT json_build_object(
                            'type', 'Feature',
                            'geometry', ST_AsGeoJSON(ST_Transform({g}, 4326))::json,
                            'properties', '{{}}'::json
                        ) AS feat
                        FROM {s}.{t}
                        WHERE {g} IS NOT NULL
                        {ord}
                        {lim}
                    ) sub
                    """
                ).format(
                    s=sql.Identifier(schema),
                    t=sql.Identifier(table),
                    g=sql.Identifier(geom_col),
                    ord=order_sql,
                    lim=limit_sql,
                )
            cur.execute(q)
            row = cur.fetchone()
            return jsonify(row[0] if row and row[0] else {"type": "FeatureCollection", "features": []})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.get("/api/suitability/<use_type>")
def suitability(use_type):
    if use_type not in PARAMS:
        return jsonify({"error": "Invalid suitability mode"}), 400
    cfg = parse_params(use_type, request.args)
    elig_expr, score_expr = score_sql_expr(use_type, cfg)
    try:
        with connect(dict_cursor=True) as conn, conn.cursor() as cur:
            cur.execute(
                sql.SQL(
                    """
                    WITH scored AS (
                        SELECT
                            cell_id,
                            geom,
                            {score} AS score,
                            COALESCE(houses_1km, 0) AS houses_1km,
                            ST_Y(ST_Transform(COALESCE(centroid, ST_Centroid(geom)), 4326)) AS lat,
                            ST_X(ST_Transform(COALESCE(centroid, ST_Centroid(geom)), 4326)) AS lon
                        FROM public.analysis_grid
                        WHERE geom IS NOT NULL AND ({elig})
                    ),
                    filtered AS (
                        SELECT * FROM scored WHERE score >= {min_s}
                    ),
                    ranked AS (
                        SELECT
                            cell_id, score, houses_1km, lat, lon,
                            ROW_NUMBER() OVER (ORDER BY score DESC, cell_id ASC) AS rn
                        FROM filtered
                    ),
                    spaced AS (
                        SELECT r.cell_id, r.score, r.houses_1km, r.lat, r.lon
                        FROM ranked r
                        WHERE r.rn = 1
                           OR NOT EXISTS (
                               SELECT 1
                               FROM ranked prev
                               JOIN public.analysis_grid g_prev ON g_prev.cell_id = prev.cell_id
                               JOIN public.analysis_grid g_cur ON g_cur.cell_id = r.cell_id
                               WHERE prev.rn < r.rn
                                 AND ST_DWithin(g_prev.geom, g_cur.geom, 2000)
                           )
                        ORDER BY r.score DESC, r.cell_id ASC
                        LIMIT 5
                    )
                    SELECT
                        (SELECT COUNT(*)::bigint FROM filtered) AS eligible_cells,
                        (SELECT COALESCE(SUM(ST_Area(geom)) / 1000000.0, 0)::float FROM filtered) AS area_km2,
                        (SELECT COALESCE(json_agg(
                            json_build_object(
                                'type', 'Feature',
                                'geometry', ST_AsGeoJSON(ST_Transform(geom, 4326))::json,
                                'properties', json_build_object('cell_id', cell_id, 'score', score)
                            )
                        ), '[]'::json) FROM filtered) AS features,
                        (SELECT COALESCE(json_agg(spaced), '[]'::json) FROM spaced) AS top_sites
                    """
                ).format(
                    score=score_expr,
                    elig=elig_expr,
                    min_s=sql.Literal(cfg["min_score"]),
                )
            )
            res = cur.fetchone()
        return jsonify(
            {
                "eligible_cells": res["eligible_cells"],
                "area_km2": res["area_km2"],
                "cells": {"type": "FeatureCollection", "features": res["features"]},
                "top": res["top_sites"],
            }
        )
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.get("/api/suitable-area/<use_type>")
def suitable_area(use_type):
    if use_type not in PARAMS:
        return jsonify({"error": "Invalid suitability mode"}), 400
    cfg = parse_params(use_type, request.args)
    elig_expr, _ = score_sql_expr(use_type, cfg)

    if use_type == "hospital":
        river_buf = max(0.0, float(cfg.get("min_river_m") or 0.0))
        road_buf = max(0.0, float(cfg.get("max_road_m") or 0.0))
        health_buf = max(0.0, float(cfg.get("min_health_m") or 0.0))
        tea_buf = max(0.0, float(cfg.get("tea_buf_m") or 0.0))
        try:
            with connect() as conn, conn.cursor() as cur:
                cur.execute(
                    sql.SQL(
                        """
                        WITH base_union AS (
                            SELECT ST_UnaryUnion(ST_Collect(geom)) AS g
                            FROM public.analysis_grid
                            WHERE geom IS NOT NULL AND ({elig})
                        ),
                        river_excl AS (
                            SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, {rbuf}))) AS g
                            FROM public.rivers
                            WHERE geom IS NOT NULL AND {rbuf} > 0
                        ),
                        road_excl AS (
                            SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, {roadbuf}))) AS g
                            FROM public.roads
                            WHERE geom IS NOT NULL AND {roadbuf} > 0
                        ),
                        health_excl AS (
                            SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, {hbuf}))) AS g
                            FROM public.facilities
                            WHERE geom IS NOT NULL AND {hbuf} > 0 AND category = 'health'
                        ),
                        tea_excl AS (
                            SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, {teabuf}))) AS g
                            FROM public.tea_estates
                            WHERE geom IS NOT NULL AND {teabuf} > 0
                        ),
                        net_geom AS (
                            SELECT ST_Multi(
                                ST_CollectionExtract(
                                    ST_MakeValid(
                                        ST_Difference(
                                            ST_Difference(
                                                ST_Difference(
                                                    ST_Difference(
                                                        COALESCE((SELECT g FROM base_union), ST_GeomFromText('POLYGON EMPTY', 32736)),
                                                        COALESCE((SELECT g FROM river_excl), ST_GeomFromText('POLYGON EMPTY', 32736))
                                                    ),
                                                    COALESCE((SELECT g FROM road_excl), ST_GeomFromText('POLYGON EMPTY', 32736))
                                                ),
                                                COALESCE((SELECT g FROM health_excl), ST_GeomFromText('POLYGON EMPTY', 32736))
                                            ),
                                            COALESCE((SELECT g FROM tea_excl), ST_GeomFromText('POLYGON EMPTY', 32736))
                                        )
                                    ),
                                    3
                                )
                            ) AS g
                        )
                        SELECT
                            COALESCE(ST_Area(g) / 1000000.0, 0)::float AS area_km2,
                            CASE WHEN g IS NULL OR ST_IsEmpty(g) THEN '[]'::json
                                 ELSE json_build_array(json_build_object(
                                     'type', 'Feature',
                                     'geometry', ST_AsGeoJSON(ST_Transform(g, 4326))::json,
                                     'properties', '{{}}'::json
                                 ))
                            END AS feats
                        FROM net_geom
                        """
                    ).format(
                        elig=elig_expr,
                        rbuf=sql.Literal(river_buf),
                        roadbuf=sql.Literal(road_buf),
                        hbuf=sql.Literal(health_buf),
                        teabuf=sql.Literal(tea_buf),
                    )
                )
                area_km2, feats = cur.fetchone()
            return jsonify({"area_km2": area_km2, "area": {"type": "FeatureCollection", "features": feats}})
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    if use_type == "tea":
        road_excl = max(0.0, float(cfg.get("max_road_m") or 0.0))
        river_excl = max(0.0, float(cfg.get("max_river_m") or 0.0))
        tea_excl = max(0.0, float(cfg.get("tea_buf_m") or 0.0))
        try:
            with connect() as conn, conn.cursor() as cur:
                cur.execute(
                    sql.SQL(
                        """
                        WITH base_union AS (
                            SELECT ST_UnaryUnion(ST_Collect(geom)) AS g
                            FROM public.analysis_grid
                            WHERE geom IS NOT NULL AND ({elig})
                        ),
                        road_excl AS (
                            SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, {roadbuf}))) AS g
                            FROM public.roads
                            WHERE geom IS NOT NULL AND {roadbuf} > 0
                        ),
                        river_excl AS (
                            SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, {riverbuf}))) AS g
                            FROM public.rivers
                            WHERE geom IS NOT NULL AND {riverbuf} > 0
                        ),
                        tea_excl AS (
                            SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, {teabuf}))) AS g
                            FROM public.tea_estates
                            WHERE geom IS NOT NULL AND {teabuf} > 0
                        ),
                        net_geom AS (
                            SELECT ST_Multi(
                                ST_CollectionExtract(
                                    ST_MakeValid(
                                        ST_Difference(
                                            ST_Difference(
                                                ST_Difference(
                                                    COALESCE((SELECT g FROM base_union), ST_GeomFromText('POLYGON EMPTY', 32736)),
                                                    COALESCE((SELECT g FROM road_excl), ST_GeomFromText('POLYGON EMPTY', 32736))
                                                ),
                                                COALESCE((SELECT g FROM river_excl), ST_GeomFromText('POLYGON EMPTY', 32736))
                                            ),
                                            COALESCE((SELECT g FROM tea_excl), ST_GeomFromText('POLYGON EMPTY', 32736))
                                        )
                                    ),
                                    3
                                )
                            ) AS g
                        )
                        SELECT
                            COALESCE(ST_Area(g) / 1000000.0, 0)::float AS area_km2,
                            CASE WHEN g IS NULL OR ST_IsEmpty(g) THEN '[]'::json
                                 ELSE json_build_array(json_build_object(
                                     'type', 'Feature',
                                     'geometry', ST_AsGeoJSON(ST_Transform(g, 4326))::json,
                                     'properties', '{{}}'::json
                                 ))
                            END AS feats
                        FROM net_geom
                        """
                    ).format(
                        elig=elig_expr,
                        roadbuf=sql.Literal(road_excl),
                        riverbuf=sql.Literal(river_excl),
                        teabuf=sql.Literal(tea_excl),
                    )
                )
                area_km2, feats = cur.fetchone()
            return jsonify({"area_km2": area_km2, "area": {"type": "FeatureCollection", "features": feats}})
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    river_buf = max(0.0, float(cfg.get("min_river_m") or cfg.get("river_buf") or 0.0))
    tea_buf = max(0.0, float(cfg.get("tea_buf_m") or 0.0))
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute(
                sql.SQL(
                    """
                    WITH base_union AS (
                        SELECT ST_UnaryUnion(ST_Collect(geom)) AS g
                        FROM public.analysis_grid
                        WHERE geom IS NOT NULL AND ({elig})
                    ),
                    river_zone AS (
                        SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, {rbuf}))) AS g
                        FROM public.rivers
                        WHERE geom IS NOT NULL AND {rbuf} > 0
                    ),
                    tea_zone AS (
                        SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, {teabuf}))) AS g
                        FROM public.tea_estates
                        WHERE geom IS NOT NULL AND {teabuf} > 0
                    ),
                    net_geom AS (
                        SELECT ST_Multi(
                            ST_CollectionExtract(
                                ST_MakeValid(
                                    ST_Difference(
                                        ST_Difference(
                                            COALESCE((SELECT g FROM base_union), ST_GeomFromText('POLYGON EMPTY', 32736)),
                                            COALESCE((SELECT g FROM river_zone), ST_GeomFromText('POLYGON EMPTY', 32736))
                                        ),
                                        COALESCE((SELECT g FROM tea_zone), ST_GeomFromText('POLYGON EMPTY', 32736))
                                    )
                                ),
                                3
                            )
                        ) AS g
                    )
                    SELECT
                        COALESCE(ST_Area(g) / 1000000.0, 0)::float AS area_km2,
                        CASE WHEN g IS NULL OR ST_IsEmpty(g) THEN '[]'::json
                             ELSE json_build_array(json_build_object(
                                 'type', 'Feature',
                                 'geometry', ST_AsGeoJSON(ST_Transform(g, 4326))::json,
                                 'properties', '{{}}'::json
                             ))
                        END AS feats
                    FROM net_geom
                    """
                ).format(
                    elig=elig_expr,
                    rbuf=sql.Literal(river_buf),
                    teabuf=sql.Literal(tea_buf),
                )
            )
            area_km2, feats = cur.fetchone()
        return jsonify({"area_km2": area_km2, "area": {"type": "FeatureCollection", "features": feats}})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.get("/api/houses-at-risk")
def houses_at_risk():
    buf = get_num(request.args, "river_buf", 100)
    try:
        with connect(dict_cursor=True) as conn, conn.cursor() as cur:
            cur.execute(
                """
                WITH rivers_union AS (
                    SELECT ST_UnaryUnion(ST_Collect(geom)) AS g
                    FROM public.rivers
                    WHERE geom IS NOT NULL
                ),
                risky AS (
                    SELECT h.geom
                    FROM public.houses h, rivers_union r
                    WHERE h.geom IS NOT NULL
                      AND r.g IS NOT NULL
                      AND ST_DWithin(h.geom, r.g, %s)
                )
                SELECT
                    (SELECT COUNT(*)::bigint FROM public.houses) AS total,
                    (SELECT COUNT(*)::bigint FROM risky) AS at_risk,
                    (SELECT COALESCE(json_agg(
                        json_build_object(
                            'type', 'Feature',
                            'geometry', ST_AsGeoJSON(ST_Transform(geom, 4326))::json,
                            'properties', '{}'::json
                        )
                    ), '[]'::json) FROM (SELECT geom FROM risky LIMIT 15000) sub) AS features
                """,
                (buf,),
            )
            row = cur.fetchone()
        feats = row["features"] or []
        return jsonify(
            {
                "total": row["total"],
                "at_risk": row["at_risk"],
                "shown": len(feats),
                "points": {"type": "FeatureCollection", "features": feats},
            }
        )
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.get("/api/inspect/<use_type>")
def inspect_point(use_type):
    if use_type not in PARAMS:
        return jsonify({"error": "Invalid suitability mode"}), 400
    lat = get_num(request.args, "lat", None, -90, 90)
    lon = get_num(request.args, "lon", None, -180, 180)
    cfg = parse_params(use_type, request.args)
    elig_expr, score_expr = score_sql_expr(use_type, cfg)
    try:
        with connect(dict_cursor=True) as conn, conn.cursor() as cur:
            cur.execute(
                sql.SQL(
                    """
                    WITH pt AS (
                        SELECT ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 32736) AS g
                    )
                    SELECT
                        ({elig}) AND ({score}) >= {min_s} AS eligible,
                        {score}::float AS score,
                        elev_m::float,
                        slope_deg::float,
                        river_dist_m::float,
                        road_dist_m::float,
                        health_dist_m::float,
                        houses_in::bigint,
                        houses_1km::bigint,
                        COALESCE(in_tea, false) AS in_tea
                    FROM public.analysis_grid, pt
                    WHERE geom IS NOT NULL
                    ORDER BY geom <-> pt.g
                    LIMIT 1
                    """
                ).format(
                    elig=elig_expr,
                    score=score_expr,
                    min_s=sql.Literal(cfg["min_score"]),
                ),
                (lon, lat),
            )
            row = cur.fetchone()
            if not row:
                return jsonify({"error": "No grid cell found near that location"}), 404
            return jsonify(row)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.get("/api/sites")
def list_sites():
    try:
        with connect(dict_cursor=True) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id,
                    name,
                    use_type,
                    score::float,
                    ST_Y(geom)::float AS lat,
                    ST_X(geom)::float AS lon
                FROM public.proposed_sites
                ORDER BY id DESC
                """
            )
            rows = cur.fetchall()
        return jsonify(rows)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.post("/api/sites")
def create_site():
    body = request.get_json(silent=True) or {}
    name = str(body.get("name") or "").strip()[:80]
    use_type = str(body.get("use_type") or "").strip()
    if not name:
        return jsonify({"error": "Site name is required"}), 400
    if use_type not in PARAMS:
        return jsonify({"error": "Invalid use_type"}), 400
    try:
        score = float(body.get("score", 0))
        lat = float(body.get("lat"))
        lon = float(body.get("lon"))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid coordinates or score"}), 400
    try:
        with connect(dict_cursor=True) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.proposed_sites (name, use_type, score, geom)
                VALUES (%s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
                RETURNING
                    id,
                    name,
                    use_type,
                    score::float,
                    ST_Y(geom)::float AS lat,
                    ST_X(geom)::float AS lon
                """,
                (name, use_type, score, lon, lat),
            )
            row = cur.fetchone()
            conn.commit()
        return jsonify(row), 201
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.delete("/api/sites/<int:site_id>")
def delete_site(site_id):
    try:
        with connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM public.proposed_sites WHERE id = %s", (site_id,))
            conn.commit()
        return jsonify({"deleted": site_id})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


if __name__ == "__main__":
    if not os.environ.get("PGPASSWORD"):
        entered = getpass.getpass("PostgreSQL password (postgres@com413_project): ")
        if entered:
            os.environ["PGPASSWORD"] = entered
    app.run(debug=True)