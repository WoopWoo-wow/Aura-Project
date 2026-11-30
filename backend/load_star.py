"""Create the star schema in your Neon database and load it from sleep_logs.

    python load_star.py

Safe to run again any time. (The API also keeps it up to date after every check-in.)
Needs DATABASE_URL in backend/.env. Reads ../db/04_star_schema.sql.
"""
import os

from dotenv import load_dotenv

from aura_ai.warehouse import StarSchemaWarehouse


def main() -> None:
    load_dotenv()
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL is missing in backend/.env")
    wh = StarSchemaWarehouse(url)
    if not wh.sql_path.exists():
        raise SystemExit(f"Cannot find {wh.sql_path}. Put db/04_star_schema.sql next to your db/01_schema.sql.")
    n = wh.install()
    print(f"Star schema ready. {n} check-in rows loaded or updated.")


if __name__ == "__main__":
    main()
