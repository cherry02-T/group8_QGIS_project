"""FAKE data for testing the code only. Never present it as Thyolo data.
It overwrites the raw.* tables, so run it only in a scratch database:
    set DATABASE_URL to a database such as thyolo_test first."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from db import connect  # noqa: E402

random.seed(1)
X0, Y0, X1, Y1 = 35.00, -16.30, 35.30, -16.00


def pt():
    return random.uniform(X0, X1), random.uniform(Y0, Y1)


def line(start, dx, dy, n=15):
    x, y = start
    out = []
    for _ in range(n):
        out.append(f"{x} {y}")
        x += dx + random.uniform(-.006, .006)
        y += dy + random.uniform(-.006, .006)
    return "LINESTRING(" + ",".join(out) + ")"


def square(x, y, r):
    return f"POLYGON(({x-r} {y-r},{x+r} {y-r},{x+r} {y+r},{x-r} {y+r},{x-r} {y-r}))"


def main():
    conn = connect()
    with conn, conn.cursor() as cur:
        if conn.info.dbname in ("thyolo", "com413_project"):
            sys.exit("Refusing to write fake data into your real project database.")

        def table(name, cols, rows):
            cur.execute(f"DROP TABLE IF EXISTS raw.{name}")
            cur.execute(f"CREATE TABLE raw.{name} ({''.join(c + ' text,' for c in cols)} geom geometry(Geometry,4326))")
            marks = "%s," * len(cols)
            cur.executemany(f"INSERT INTO raw.{name} VALUES ({marks} ST_GeomFromText(%s,4326))", rows)

        table("boundary", [], [(square(35.15, -16.15, .15),)])
        table("rivers", ["name"], [(f"River {i}", line((X0, Y0 + .05 * i), .02, .002)) for i in range(1, 6)])
        table("roads", ["name", "highway"],
              [(f"Road {i}", "secondary", line((X0 + .06 * i, Y0), .001, .021)) for i in range(5)]
              + [(f"Track {i}", "track", line((X0, Y0 + .07 * i), .021, .001)) for i in range(5)])
        table("facilities", ["name", "amenity"],
              [(f"Clinic {i}", "clinic", "POINT(%f %f)" % pt()) for i in range(6)]
              + [(f"School {i}", "school", "POINT(%f %f)" % pt()) for i in range(8)])
        houses = []
        for _ in range(40):
            cx, cy = pt()
            houses += [("POINT(%f %f)" % (random.gauss(cx, .006), random.gauss(cy, .006)),) for _ in range(150)]
        table("houses", [], houses)
        table("tea_estates", ["name"], [("Estate A", square(35.08, -16.08, .025)), ("Estate B", square(35.22, -16.20, .02))])
    conn.close()
    print("Fake raw layers written.")


def terrain():
    conn = connect()
    with conn, conn.cursor() as cur:
        if conn.info.dbname in ("thyolo", "com413_project"):
            sys.exit("Refusing to write fake data into your real project database.")
        cur.execute("DROP TABLE IF EXISTS raw.grid_terrain")
        cur.execute("""CREATE TABLE raw.grid_terrain AS SELECT cell_id,
            600 + 600 * (ST_X(centroid) - min(ST_X(centroid)) OVER ()) /
              NULLIF(max(ST_X(centroid)) OVER () - min(ST_X(centroid)) OVER (), 0) AS elev_mean,
            abs(sin(ST_X(centroid)/1700) * cos(ST_Y(centroid)/2100)) * 28 AS slope_mean
            FROM analysis_grid""")
    conn.close()
    print("Fake terrain written.")


if __name__ == "__main__":
    terrain() if "terrain" in sys.argv else main()
