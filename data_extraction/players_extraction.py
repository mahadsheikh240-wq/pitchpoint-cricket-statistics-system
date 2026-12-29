
import os
import time
import sqlite3
import requests
from pathlib import Path
from dotenv import load_dotenv

# Get the directory containing this Python file
BASE_DIR = Path(__file__).resolve().parent

# Load API keys from data_extraction/.env
load_dotenv(BASE_DIR / ".env")

API_KEY = os.getenv("CRICKET_API_KEY_1")

URL = "https://api.cricketdatabase.com/v1/players"

# Database location: database/pitchpoint.db
DB_NAME = BASE_DIR.parent / "database" / "pitchpoint.db"

# Only fetch one page for today's initial test.
MAX_PAGES_PER_RUN = 1

headers = {
    "Authorization": f"Bearer {API_KEY}"
}

try:
    with sqlite3.connect(DB_NAME) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS players (
                player_id TEXT PRIMARY KEY,
                player_name TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS extraction_progress (
                task TEXT PRIMARY KEY,
                last_page INTEGER NOT NULL
            )
        """)

        row = conn.execute("""
            SELECT last_page
            FROM extraction_progress
            WHERE task = 'players'
        """).fetchone()

        current_page = row[0] + 1 if row else 1

        for _ in range(MAX_PAGES_PER_RUN):

            print(f"\nFetching page {current_page}...")

            response = requests.get(
                URL,
                headers=headers,
                params={"page": current_page, "limit": 50},
                timeout=30
            )

            print("Status Code:", response.status_code)
            response.raise_for_status()

            result = response.json()
            players = result["data"]

            for player in players:
                conn.execute("""
                    INSERT OR IGNORE INTO players
                    (player_id, player_name)
                    VALUES (?, ?)
                """, (
                    player["player"],
                    player["name"]
                ))

            conn.execute("""
                INSERT OR REPLACE INTO extraction_progress
                (task, last_page)
                VALUES ('players', ?)
            """, (current_page,))

            conn.commit()

            print("Players received:", len(players))
            print("Players saved:", conn.execute(
                "SELECT COUNT(*) FROM players"
            ).fetchone()[0])

            if not result["meta"].get("next_page"):
                print("All pages fetched!")
                break

            current_page = result["meta"]["next_page"]

            time.sleep(7)

except requests.exceptions.RequestException as error:
    print("API request failed:", error)

except sqlite3.Error as error:
    print("Database error:", error)
