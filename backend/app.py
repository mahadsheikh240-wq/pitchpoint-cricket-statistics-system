import sqlite3
from pathlib import Path
from difflib import get_close_matches

from flask import Flask, jsonify, request, send_from_directory

try:
    from workers import WorkerEntrypoint, wsgi
    from pyodide.ffi import run_sync
    ON_CLOUDFLARE = True
except ImportError:
    ON_CLOUDFLARE = False

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "database" / "pitchpoint.db"
FRONTEND_DIR = BASE_DIR / "frontend"

app = Flask(
    __name__,
    static_folder=str(FRONTEND_DIR),
    static_url_path=""
)

_cf_env = None


def query_all(sql, params=()):
    """Run a SELECT query on Cloudflare D1 (live) or SQLite (local)."""
    if ON_CLOUDFLARE:
        env = (
            _cf_env
            or request.environ.get("env")
            or request.environ.get("cloudflare.env")
        )
        if env is None or not hasattr(env, "DB"):
            raise RuntimeError("Cloudflare D1 binding 'DB' not found in env.")

        stmt = env.DB.prepare(sql)
        if params:
            stmt = stmt.bind(*params)
        result = run_sync(stmt.all())
        rows = result.results
        return rows.to_py() if hasattr(rows, "to_py") else list(rows)

    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(sql, params).fetchall()]


def find_player(players, search):
    """Return (player, suggestions). Open a player only when it is safe."""
    search = " ".join(search.casefold().split())
    names = {p["player_name"].casefold(): p for p in players}

    # 1. Exact name (capital letters do not matter)
    if search in names:
        return names[search], []

    # 2. Part of a name, such as "kohli" or "babar"
    partial = [p for name, p in names.items() if search in name]
    if len(partial) == 1:
        return partial[0], []
    if partial:
        return None, partial[:10]

    # 3. Same last name and first letter: "virat kohli" -> "V Kohli"
    words = search.split()
    found = [
        name for name in names
        if len(words) > 1
        and name.split()[-1] == words[-1]
        and name[0] == words[0][0]
    ]

    # 4. Spelling mistakes in the full name
    found += get_close_matches(search, list(names), n=5, cutoff=0.70)

    # 5. Spelling mistakes in the last name
    last_names = {name.split()[-1] for name in names}
    close = get_close_matches(words[-1], list(last_names), n=3, cutoff=0.75)
    found += [name for name in names if name.split()[-1] in close]

    # Remove repeats. These are only suggestions, the user picks one.
    return None, [names[name] for name in dict.fromkeys(found)][:5]


@app.route("/")
def home():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/api/player")
def search_player():

    player_name = request.args.get("q", "").strip()

    if not player_name:
        return jsonify({"error": "Please enter a player name."}), 400

    try:
        players = query_all("""
            SELECT player_id, player_name
            FROM players
        """)

        player, suggestions = find_player(players, player_name)

        if suggestions:
            return jsonify({
                "message": "Did you mean one of these players?",
                "matches": suggestions
            })

        if not player:
            return jsonify({
                "error": "Player not found. Check the spelling and try again."
            }), 404

        # Retrieve all three formats
        statistics = query_all("""
            SELECT *
            FROM player_statistics
            WHERE player_id = ?
            ORDER BY CASE format
                WHEN 'test' THEN 1
                WHEN 'odi' THEN 2
                WHEN 't20i' THEN 3
            END
        """, (player["player_id"],))

        return jsonify({
            "player_id": player["player_id"],
            "player_name": player["player_name"],
            "statistics": [dict(row) for row in statistics]
        })

    except Exception as error:
        print("Database error:", error)
        return jsonify({"error": "Something went wrong. Please try again."}), 500


if ON_CLOUDFLARE:
    class Default(WorkerEntrypoint):
        async def fetch(self, req):
            global _cf_env
            _cf_env = self.env
            return await wsgi.fetch(app, req, self.env)


if __name__ == "__main__":
    app.run(debug=False)