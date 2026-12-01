import os
import sys

try:
    from backend.db import connect
except ImportError:
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
    from db import connect


DB_DIR = os.path.dirname(os.path.abspath(__file__))

STEPS = {
    "schema": "01_schema.sql",
    "load": "02_load_and_grid.sql",
    "terrain": "03_terrain.sql",
    "functions": "04_functions.sql",
}


def run_sql_file(filename: str) -> None:
    path = os.path.join(DB_DIR, filename)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"SQL file not found: {path}")
    with open(path, encoding="utf-8") as f:
        sql_text = f.read()

    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql_text)
        conn.commit()
    print(f"[OK] Executed {filename}")


def run_check() -> None:
    with connect() as conn, conn.cursor() as cur:
        tables = [
            "boundary",
            "rivers",
            "roads",
            "facilities",
            "houses",
            "tea_estates",
            "analysis_grid",
            "proposed_sites",
        ]
        print("=== Table Row Counts ===")
        for t in tables:
            cur.execute(f"SELECT COUNT(*) FROM public.{t}")
            cnt = cur.fetchone()[0]
            print(f"  public.{t}: {cnt:,}")

        cur.execute("SELECT category, COUNT(*) FROM public.facilities GROUP BY category ORDER BY category")
        fac_rows = cur.fetchall()
        print("=== Facilities by Category ===")
        for cat, cnt in fac_rows:
            print(f"  {cat}: {cnt:,}")

        cur.execute(
            """
            SELECT
                COUNT(*),
                COUNT(elev_m),
                COUNT(slope_deg),
                COUNT(health_dist_m)
            FROM public.analysis_grid
            """
        )
        total, elev_cnt, slope_cnt, health_cnt = cur.fetchone()
        print("=== Analysis Grid Coverage ===")
        print(f"  total cells:      {total:,}")
        print(f"  with elev_m:      {elev_cnt:,}")
        print(f"  with slope_deg:   {slope_cnt:,}")
        print(f"  with health_dist: {health_cnt:,}")


def main() -> None:
    args = sys.argv[1:]
    if not args or args[0] == "all":
        for key in ("schema", "load", "terrain", "functions"):
            run_sql_file(STEPS[key])
        run_check()
        return

    cmd = args[0].lower()
    if cmd == "check":
        run_check()
    elif cmd in STEPS:
        run_sql_file(STEPS[cmd])
    else:
        print("Usage: python setup_db.py [all|schema|load|terrain|functions|check]")
        sys.exit(1)


if __name__ == "__main__":
    main()