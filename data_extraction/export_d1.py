"""Turn the local database into a SQL file for Cloudflare D1.

Run:  python data_extraction/export_d1.py
"""
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "database" / "pitchpoint.db"
SQL_PATH = ROOT / "cloudflare" / "data.sql"

# Only the website's tables. The child table is dropped first.
TABLES = ["players", "player_statistics"]


def main():
    db = sqlite3.connect(DB_PATH)
    lines = [f"DROP TABLE IF EXISTS {t};" for t in reversed(TABLES)]

    for table in TABLES:
        create = db.execute(
            "SELECT sql FROM sqlite_master WHERE name = ?", (table,)
        ).fetchone()[0]
        # WITHOUT ROWID: each row counts as one write on Cloudflare, not two
        lines.append(create + " WITHOUT ROWID;")

        # quote() makes every value safe to put inside SQL
        columns = [c[1] for c in db.execute(f"PRAGMA table_info({table})")]
        values = " || ',' || ".join(f"quote({c})" for c in columns)
        rows = [f"({r[0]})" for r in db.execute(
            f"SELECT {values} FROM {table}")]

        # Many rows per INSERT, but under D1's size limit
        for start in range(0, len(rows), 200):
            batch = ",".join(rows[start:start + 200])
            lines.append(f"INSERT INTO {table} VALUES {batch};")
        print(f"{table}: {len(rows)} rows")

    db.close()
    SQL_PATH.write_text("\n".join(lines), encoding="utf-8")
    print("Saved", SQL_PATH)


if __name__ == "__main__":
    main()