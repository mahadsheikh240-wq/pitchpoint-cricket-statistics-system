"""Create the cricket database once, then only add new matches.

Run:  python data_extraction/sync.py          (normal run)
      python data_extraction/sync.py --full   (count every match again)
"""
import csv
import io
import json
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ALL_URL = "https://cricsheet.org/downloads/all_json.zip"
RECENT_URL = "https://cricsheet.org/downloads/recently_added_30_json.zip"
PEOPLE_URL = "https://cricsheet.org/register/people.csv"
WIKIDATA_URL = "https://query.wikidata.org/sparql"
DB_PATH = Path(__file__).resolve().parents[1] / "database" / "pitchpoint.db"
FORMATS = ["test", "odi", "t20i"]

# After a longer gap the recent file may miss matches, so count all again
MAX_GAP_DAYS = 25

# Only these ways of getting out count as the bowler's wicket
BOWLER_WICKETS = {"bowled", "caught", "caught and bowled",
                  "lbw", "stumped", "hit wicket"}
NOT_OUT = {"retired hurt", "retired not out"}


# ---------- Step 1: download ----------
def download(url, folder):
    path = Path(folder) / "matches.zip"  # temporary, deleted after the run
    print("Downloading", url.split("/")[-1], flush=True)
    problem = ""

    # The website sometimes sends something else, so try a few times
    for attempt in range(1, 5):
        try:
            request = urllib.request.Request(url, headers={
                "User-Agent": "pitchpoint-student-project/1.0"})
            with urllib.request.urlopen(request, timeout=120) as response:
                with open(path, "wb") as file:
                    shutil.copyfileobj(response, file)
            if zipfile.is_zipfile(path):
                return path
            start = path.read_bytes()[:200]
            problem = f"got {path.stat().st_size} bytes, not a zip: {start}"
        except OSError as error:
            problem = str(error)

        print(f"Attempt {attempt} failed: {problem}", flush=True)
        if attempt < 4:
            time.sleep(attempt * 30)

    sys.exit("Download failed. Database was not changed. Try again later.")


# ---------- Full names: "RG Sharma" becomes "Rohit Sharma" ----------
def fetch(url, data=None):
    request = urllib.request.Request(url, data=data, headers={
        "User-Agent": "pitchpoint-student-project/1.0",
        "Accept": "application/sparql-results+json, text/csv"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read().decode("utf-8")


def full_names(names):
    print("Getting full names...")
    # Wikidata knows each full name by the player's ESPNcricinfo number
    query = """SELECT ?id ?name ?lang WHERE {
        ?player wdt:P2697 ?id ; rdfs:label ?name .
        BIND(LANG(?name) AS ?lang) FILTER(?lang IN ("en", "mul"))
    }"""
    data = urllib.parse.urlencode({"query": query}).encode()
    rows = json.loads(fetch(WIKIDATA_URL, data))["results"]["bindings"]
    # English names go last, so they win over the general ones
    rows.sort(key=lambda row: row["lang"]["value"] == "en")
    wiki = {row["id"]["value"]: row["name"]["value"] for row in rows}

    # Cricsheet's list links its player IDs to ESPNcricinfo numbers
    result = dict(names)
    for person in csv.DictReader(io.StringIO(fetch(PEOPLE_URL))):
        player_id = person["identifier"]
        name = wiki.get(person.get("key_cricinfo"))
        if player_id in result and name:
            result[player_id] = name

    changed = sum(result[i] != names[i] for i in names)
    print(f"Full names found: {changed}")
    return result


# ---------- Step 2: read matches and add up stats ----------
def new_total():
    return {"matches": 0, "innings": 0, "runs": 0, "balls": 0, "outs": 0,
            "high": 0, "hundreds": 0, "fifties": 0, "wickets": 0,
            "conceded": 0, "bowled": 0, "fives": 0, "best": None}


def match_format(info):
    kind = info.get("match_type")
    if kind == "Test":
        return "test"
    if kind == "ODI":
        return "odi"
    if kind == "T20" and info.get("team_type") == "international":
        return "t20i"
    return None  # league and domestic matches are not counted


def read_match(match, names, teams, totals):
    info = match["info"]
    ids = info.get("registry", {}).get("people", {})
    fmt = match_format(info)
    date = str(info["dates"][-1])

    # Remember every player, even from league matches
    for team, squad in info.get("players", {}).items():
        for name in squad:
            player_id = ids.get(name)
            if not player_id:
                continue
            names[player_id] = name
            if info.get("team_type") == "international":
                teams[player_id] = team
            if fmt:
                total = totals.setdefault((player_id, fmt), new_total())
                total["matches"] += 1

    if not fmt:
        return None, date

    def get(name):
        return totals.setdefault((ids.get(name, name), fmt), new_total())

    for innings in match.get("innings", []):
        if innings.get("super_over"):
            continue

        scores = {}   # batter -> runs in this innings
        bowling = {}  # bowler -> [wickets, runs given]

        for over in innings.get("overs", []):
            for ball in over["deliveries"]:
                batter, bowler = ball["batter"], ball["bowler"]
                runs = ball["runs"]
                extras = ball.get("extras", {})

                scores.setdefault(batter, 0)
                scores.setdefault(ball["non_striker"], 0)
                scores[batter] += runs["batter"]
                if "wides" not in extras:
                    get(batter)["balls"] += 1

                # Byes, leg byes and penalties are not the bowler's fault
                given = runs["total"] - sum(
                    extras.get(k, 0) for k in ("byes", "legbyes", "penalty"))
                figures = bowling.setdefault(bowler, [0, 0])
                figures[1] += given
                if "wides" not in extras and "noballs" not in extras:
                    get(bowler)["bowled"] += 1

                for wicket in ball.get("wickets", []):
                    out = wicket["player_out"]
                    scores.setdefault(out, 0)
                    if wicket["kind"] not in NOT_OUT:
                        get(out)["outs"] += 1
                    if wicket["kind"] in BOWLER_WICKETS:
                        figures[0] += 1

        for name, score in scores.items():
            total = get(name)
            total["innings"] += 1
            total["runs"] += score
            total["high"] = max(total["high"], score)
            total["hundreds"] += score >= 100
            total["fifties"] += 50 <= score < 100

        for name, (wickets, given) in bowling.items():
            total = get(name)
            total["wickets"] += wickets
            total["conceded"] += given
            total["fives"] += wickets >= 5
            # More wickets is better, then fewer runs
            figure = (wickets, -given)
            if total["best"] is None or figure > total["best"]:
                total["best"] = figure

    return fmt, date


# ---------- Step 3: turn totals into database rows ----------
def divide(a, b, times=1):
    return round(a * times / b, 2) if b else None


def make_row(player_id, fmt, t, date):
    if t is None:  # never played this format
        return (player_id, fmt) + (None,) * 16
    batted = t["innings"] > 0
    bowled = t["best"] is not None

    def bat(value):
        return value if batted else None

    def bowl(value):
        return value if bowled else None

    return (
        player_id, fmt, t["matches"], t["innings"], bat(t["runs"]),
        divide(t["runs"], t["outs"]), divide(t["runs"], t["balls"], 100),
        bat(t["high"]), bat(t["hundreds"]), bat(t["fifties"]),
        bowl(t["wickets"]), divide(t["conceded"], t["wickets"]),
        divide(t["conceded"], t["bowled"], 6),
        divide(t["bowled"], t["wickets"]),
        f'{t["best"][0]}-{-t["best"][1]}' if bowled else None,
        bowl(t["fives"]), date, None)


def best_name(short, full):
    """Use the long name only when the short one has initials, like "RG"."""
    first = short.split()[0]
    return full if full and first.isupper() else short


def unique_names(names, teams, totals):
    """The most experienced player keeps the plain name.
    Others with the same name get their country added."""
    played = {}
    for (player_id, _), total in totals.items():
        played[player_id] = played.get(player_id, 0) + total["matches"]

    result, used = {}, set()
    for player_id in sorted(names, key=lambda i: (-played.get(i, 0), i)):
        name = names[player_id]
        if name in used:
            country = teams.get(player_id, "other")
            label, number = f"{name} ({country})", 2
            while label in used:
                label = f"{name} ({country} {number})"
                number += 1
            name = label
        used.add(name)
        result[player_id] = name
    return result


# ---------- Step 4: the database ----------
TOTAL_KEYS = list(new_total())[:-1]  # every total except "best"


def create_tables(db):
    # Used by the website
    db.execute("""CREATE TABLE IF NOT EXISTS players (
        player_id TEXT PRIMARY KEY, player_name TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS player_statistics (
        player_id TEXT, format TEXT, matches INTEGER, innings INTEGER,
        runs INTEGER, average REAL, strike_rate REAL, highest_score INTEGER,
        hundreds INTEGER, fifties INTEGER, wickets INTEGER,
        bowling_average REAL, economy REAL, bowling_strike_rate REAL,
        best_bowling TEXT, five_wicket_hauls INTEGER, data_through TEXT,
        coverage_complete INTEGER,
        PRIMARY KEY (player_id, format),
        FOREIGN KEY (player_id) REFERENCES players(player_id))""")

    # Used by this script to update without counting twice
    db.execute("""CREATE TABLE IF NOT EXISTS people (
        player_id TEXT PRIMARY KEY, short_name TEXT,
        full_name TEXT, team TEXT)""")
    columns = ", ".join(f"{key} INTEGER" for key in TOTAL_KEYS)
    db.execute(f"""CREATE TABLE IF NOT EXISTS totals (
        player_id TEXT, format TEXT, {columns},
        best_wickets INTEGER, best_runs INTEGER,
        PRIMARY KEY (player_id, format))""")
    db.execute("CREATE TABLE IF NOT EXISTS matches_done "
               "(match_id TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE IF NOT EXISTS info "
               "(key TEXT PRIMARY KEY, value TEXT)")


def load(db):
    """Read what was counted in earlier runs."""
    names, full, teams, totals = {}, {}, {}, {}
    for player_id, short, full_name, team in db.execute("SELECT * FROM people"):
        names[player_id] = short
        full[player_id] = full_name
        if team:
            teams[player_id] = team
    for row in db.execute("SELECT * FROM totals"):
        total = dict(zip(TOTAL_KEYS, row[2:-2]))
        wickets, runs = row[-2:]
        total["best"] = None if wickets is None else (wickets, -runs)
        totals[(row[0], row[1])] = total
    done = {row[0] for row in db.execute("SELECT match_id FROM matches_done")}
    last = db.execute(
        "SELECT value FROM info WHERE key = 'last_date'").fetchone()
    return names, full, teams, totals, done, last[0] if last else ""


def needs_full_run(db):
    row = db.execute("SELECT julianday('now') - julianday(value) "
                     "FROM info WHERE key = 'last_run'").fetchone()
    return row is None or row[0] > MAX_GAP_DAYS


def insert(db, table, rows):
    rows = list(rows)
    if rows:
        marks = ",".join("?" * len(rows[0]))
        db.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)


def save(db, names, full, teams, totals, done, last_date):
    # The website lists only players who have Test, ODI or T20I stats.
    # Everyone else stays saved in the "people" table.
    listed = {player_id for player_id, _ in totals}
    shown = unique_names(
        {i: best_name(names[i], full.get(i)) for i in names if i in listed},
        teams, totals)

    for table in ("player_statistics", "players", "people",
                  "totals", "matches_done"):
        db.execute(f"DELETE FROM {table}")

    insert(db, "players", shown.items())
    insert(db, "player_statistics",
           (make_row(p, f, totals.get((p, f)), last_date)
            for p in shown for f in FORMATS))
    insert(db, "people",
           ((i, names[i], full.get(i), teams.get(i)) for i in names))
    rows = []
    for (player_id, fmt), total in totals.items():
        best = total["best"]
        rows.append((player_id, fmt, *(total[k] for k in TOTAL_KEYS),
                     best[0] if best else None, -best[1] if best else None))
    insert(db, "totals", rows)
    insert(db, "matches_done", ((match_id,) for match_id in done))
    db.execute("INSERT OR REPLACE INTO info VALUES ('last_date', ?)",
               (last_date,))
    db.execute("INSERT OR REPLACE INTO info VALUES ('last_run', date('now'))")


def update(db, full_run):
    names, full, teams, totals, done, last_date = load(db)
    old_players = db.execute("SELECT COUNT(*) FROM people").fetchone()[0]
    if full_run:
        names, full_new, teams, totals, done, last_date = {}, {}, {}, {}, set(), ""

    new_matches = 0
    with tempfile.TemporaryDirectory() as folder:
        path = download(ALL_URL if full_run else RECENT_URL, folder)
        print("Reading matches...")
        with zipfile.ZipFile(path) as archive:
            for file in archive.namelist():
                match_id = Path(file).stem
                if not file.endswith(".json") or match_id in done:
                    continue  # already counted
                with archive.open(file) as data:
                    _, date = read_match(json.load(data), names, teams, totals)
                done.add(match_id)
                last_date = max(last_date, date)
                new_matches += 1

    # Never replace good data with much less data
    if full_run and (not names or len(names) < old_players * 0.95):
        raise RuntimeError(f"only {len(names)} players found")

    try:
        found = full_names(names)
        full.update({i: n for i, n in found.items() if n != names[i]})
    except Exception as error:
        # Keep the names we already have and try again next run
        print("Could not get full names:", error)

    save(db, names, full, teams, totals, done, last_date)
    print(f"Done: {new_matches} new matches, {len(names)} people, "
          f"up to {last_date}")


def main():
    DB_PATH.parent.mkdir(exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    try:
        with db:  # all changes are saved together, or none of them
            db.execute("BEGIN")
            create_tables(db)
            update(db, "--full" in sys.argv or needs_full_run(db))
    finally:
        db.close()


if __name__ == "__main__":
    main()