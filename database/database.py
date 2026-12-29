
import sqlite3
from pathlib import Path

# Get the directory containing this Python file
BASE_DIR = Path(__file__).resolve().parent

# Database location
DB_NAME = BASE_DIR / "pitchpoint.db"

# Connect to the database (creates it if it doesn't exist)
connection = sqlite3.connect(DB_NAME)

# Create a cursor to execute SQL commands
cursor = connection.cursor()

# Table 1: Store player information
cursor.execute("""
CREATE TABLE IF NOT EXISTS players (
    player_id TEXT PRIMARY KEY,
    player_name TEXT NOT NULL
)
""")

# Table 2: Store player statistics
cursor.execute("""
CREATE TABLE IF NOT EXISTS player_statistics (
    player_id TEXT,
    format TEXT,
    matches INTEGER,
    innings INTEGER,
    runs INTEGER,
    average REAL,
    strike_rate REAL,
    highest_score INTEGER,
    hundreds INTEGER,
    fifties INTEGER,
    wickets INTEGER,
    bowling_average REAL,
    economy REAL,
    bowling_strike_rate REAL,
    best_bowling TEXT,
    five_wicket_hauls INTEGER,
    data_through TEXT,
    coverage_complete INTEGER,

    PRIMARY KEY (player_id, format),
    FOREIGN KEY (player_id) REFERENCES players(player_id)
)
""")

# Save changes and close the connection
connection.commit()
connection.close()

print("Database and tables created successfully!")
