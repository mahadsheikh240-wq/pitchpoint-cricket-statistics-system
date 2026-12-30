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

        # Exact match
        player = next(
            (
                p for p in players
                if p["player_name"].casefold() == player_name.casefold()
            ),
            None
        )

        # Partial match
        if not player:
            matches = [
                p for p in players
                if player_name.casefold() in p["player_name"].casefold()
            ]

            if len(matches) > 1:
                return jsonify({
                    "message": "Multiple players found.",
                    "matches": [dict(p) for p in matches[:10]]
                })

            if len(matches) == 1:
                player = matches[0]

        # Spelling correction / fuzzy matching
        if not player:
            names = [p["player_name"] for p in players]

            close_names = get_close_matches(
                player_name,
                names,
                n=5,
                cutoff=0.60
            )

            if len(close_names) > 1:
                return jsonify({
                    "message": "Did you mean one of these players?",
                    "matches": [
                        dict(p) for p in players
                        if p["player_name"] in close_names
                    ]
                })

            if len(close_names) == 1:
                player = next(
                    p for p in players
                    if p["player_name"] == close_names[0]
                )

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
        return jsonify({"error": str(error)}), 500


if ON_CLOUDFLARE:
    class Default(WorkerEntrypoint):
        async def fetch(self, req):
            global _cf_env
            _cf_env = self.env
            return await wsgi.fetch(app, req, self.env)


if __name__ == "__main__":
    app.run(debug=True)