from pathlib import Path
import os
import psycopg2

DB_HOST = "localhost"
DB_PORT = 5432
DB_NAME = "com413_project"
DB_USER = "postgres"


def get_password() -> str | None:
    pw = os.environ.get("PGPASSWORD")
    return pw if pw else None


def connect(dict_cursor: bool = False):
    options = {
        "host": DB_HOST,
        "port": DB_PORT,
        "dbname": DB_NAME,
        "user": DB_USER,
    }
    password = get_password()
    if password:
        options["password"] = password
    conn = psycopg2.connect(**options)
    if dict_cursor:
        from psycopg2.extras import RealDictCursor
        conn.cursor_factory = RealDictCursor
    return conn
