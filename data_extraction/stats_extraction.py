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

# Database location: database/pitchpoint.db
DB_NAME = BASE_DIR.parent / "database" / "pitchpoint.db"

URL = "https://api.cricketdatabase.com/v1/players/{}/stats"

FORMATS = ["test", "odi", "t20i"]

# Fetch a player again after this many days
REFRESH_DAYS = 7

API_KEYS = [
    os.getenv("CRICKET_API_KEY_1"),
    os.getenv("CRICKET_API_KEY_2"),
    os.getenv("CRICKET_API_KEY_3")
]

API_KEYS = [key for key in API_KEYS if key]

if not API_KEYS:
    raise ValueError("No API keys found in .env file")

# Track request timing separately for each API key
last_request = {key: 0 for key in API_KEYS}

# Keys that have reached their quota or been rejected
unavailable_keys = set()


def get_format_stats(section, format_name):
    """Get statistics for one format from a dictionary or list."""

    if isinstance(section, dict):
        result = section.get(format_name, {})
        return result if isinstance(result, dict) else {}

    if isinstance(section, list):
        for item in section:
            if not isinstance(item, dict):
                continue

            item_format = (
                item.get("format")
                or item.get("type")
                or item.get("match_type")
            )

            if isinstance(item_format, str):
                if item_format.lower() == format_name:
                    stats = item.get("stats", item)
                    return stats if isinstance(stats, dict) else {}

    return {}


def save_statistics(conn, player_id, data):

    batting_data = data.get("batting", {})
    bowling_data = data.get("bowling", {})

    scope = data.get("scope")
    if not isinstance(scope, dict):
        scope = {}

    complete = scope.get("complete")

    if isinstance(bowling_data, list):
        print("  Note: Bowling data returned as a list.")

    for format_name in FORMATS:

        batting = get_format_stats(batting_data, format_name)
        bowling = get_format_stats(bowling_data, format_name)

        matches = batting.get("matches")

        if matches is None:
            matches = bowling.get("matches")

        # If the API sends nothing, do not erase the old values
        action = "REPLACE" if batting or bowling else "IGNORE"

        conn.execute(f"""
            INSERT OR {action} INTO player_statistics (
                player_id,
                format,
                matches,
                innings,
                runs,
                average,
                strike_rate,
                highest_score,
                hundreds,
                fifties,
                wickets,
                bowling_average,
                economy,
                bowling_strike_rate,
                best_bowling,
                five_wicket_hauls,
                data_through,
                coverage_complete
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            player_id,
            format_name,
            matches,
            batting.get("innings"),
            batting.get("runs"),
            batting.get("average"),
            batting.get("strike_rate"),
            batting.get("high_score"),
            batting.get("hundreds"),
            batting.get("fifties"),
            bowling.get("wickets"),
            bowling.get("average"),
            bowling.get("economy"),
            bowling.get("strike_rate"),
            bowling.get("best"),
            bowling.get("five_fors"),
            data.get("data_through"),
            int(complete) if complete is not None else None
        ))


def is_recently_updated(conn, player_id):
    """Check whether this player was fetched in the last few days."""

    result = conn.execute("""
        SELECT 1
        FROM update_log
        WHERE player_id = ?
          AND updated_at > datetime('now', ?)
    """, (player_id, f"-{REFRESH_DAYS} days")).fetchone()

    return result is not None


def main():

    successful = 0
    skipped = 0
    failed = 0
    key_position = 0

    try:
        with sqlite3.connect(DB_NAME) as conn:

            # Remembers when each player was last fetched
            conn.execute("""
                CREATE TABLE IF NOT EXISTS update_log (
                    player_id TEXT PRIMARY KEY,
                    updated_at TEXT NOT NULL
                )
            """)

            players = conn.execute("""
                SELECT player_id, player_name
                FROM players
            """).fetchall()

            total = len(players)

            print("Total players:", total)
            print("Available API keys:", len(API_KEYS))

            for index, (player_id, player_name) in enumerate(players, 1):

                if is_recently_updated(conn, player_id):
                    skipped += 1
                    print(f"[{index}/{total}] Skipped: {player_name}")
                    continue

                print(f"\n[{index}/{total}] Fetching: {player_name}")

                saved = False
                attempts = 0

                while attempts < len(API_KEYS):

                    available_keys = [
                        key for key in API_KEYS
                        if key not in unavailable_keys
                    ]

                    if not available_keys:
                        print("All API keys exhausted or unavailable.")
                        break

                    key = available_keys[
                        key_position % len(available_keys)
                    ]
                    key_position += 1
                    attempts += 1

                    # Respect the per-key request limit
                    wait = 6.2 - (
                        time.monotonic() - last_request[key]
                    )

                    if wait > 0:
                        time.sleep(wait)

                    try:
                        response = requests.get(
                            URL.format(player_id),
                            headers={
                                "Authorization": f"Bearer {key}"
                            },
                            timeout=30
                        )

                        last_request[key] = time.monotonic()

                        if response.status_code == 429:
                            print("API quota/rate limit reached for key.")
                            unavailable_keys.add(key)
                            continue

                        if response.status_code in (401, 403):
                            print("API key rejected.")
                            unavailable_keys.add(key)
                            continue

                        response.raise_for_status()

                        result = response.json()
                        data = result.get("data")

                        if not isinstance(data, dict):
                            raise ValueError(
                                "Unexpected API response structure."
                            )

                        save_statistics(conn, player_id, data)
                        conn.execute(
                            "INSERT OR REPLACE INTO update_log "
                            "VALUES (?, datetime('now'))",
                            (player_id,)
                        )
                        conn.commit()

                        successful += 1
                        saved = True

                        print(f"Saved: {player_name}")
                        break

                    except requests.exceptions.RequestException as error:
                        print("Request failed:", error)

                    except (ValueError, sqlite3.Error) as error:
                        print("Data/database error:", error)
                        break

                if not saved:
                    failed += 1
                    print(f"Could not save: {player_name}")

            print("\n========== SUMMARY ==========")
            print("Total players:", total)
            print("Successfully processed:", successful)
            print("Recently updated:", skipped)
            print("Failed:", failed)

            print(
                "Total statistics rows:",
                conn.execute(
                    "SELECT COUNT(*) FROM player_statistics"
                ).fetchone()[0]
            )

            print(
                "Players with three records:",
                conn.execute("""
                    SELECT COUNT(*)
                    FROM (
                        SELECT player_id
                        FROM player_statistics
                        GROUP BY player_id
                        HAVING COUNT(*) = 3
                    )
                """).fetchone()[0]
            )

    except sqlite3.Error as error:
        print("Database error:", error)


if __name__ == "__main__":
    main()