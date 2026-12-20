import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from flask import current_app, g
from werkzeug.security import generate_password_hash

# Default salted scrypt hash seeded on fresh database initialization.
# Plaintext credentials are never stored in application code or client bundles.
# Override at initial bootstrap with the ESPODIA_INITIAL_ADMIN_PASSWORD env var.
_DEFAULT_INITIAL_PASSWORD_HASH = (
    "scrypt:32768:8:1$3mf75O2lOyw17AU0$"
    "f2af93950bccee995d48cafd49ad0dae21ba9c5ccd492b3b929d0794b0e30cd10"
    "f1b049ec3ea9f64fea14faa7b734228b12b548df620bcee55e128cd824fa171"
)

DEFAULT_EVENT_SETTINGS = {
    "event_name": "ESPODIA",
    "event_year": "2K26",
    "event_label": "OFFICIAL SPORTS MEET",
    "event_tagline": "THE SPIRIT OF COMPETITION",
    "event_description": "One arena. One spirit. Endless possibilities.",
    "event_venue": "MIC Darul Irshad Academy",
    "live_wall_refresh_seconds": "10",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
    except sqlite3.OperationalError:
        pass
    conn.execute("PRAGMA busy_timeout = 10000;")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = _connect(Path(current_app.config["DATABASE_PATH"]))
    return g.db


def close_db(_error: Optional[BaseException] = None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS admin_settings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS programme_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    entry_type TEXT NOT NULL DEFAULT 'individual'
        CHECK (entry_type IN ('individual', 'team')),
    max_per_team INTEGER NOT NULL DEFAULT 3,
    points_1st REAL NOT NULL DEFAULT 3,
    points_2nd REAL NOT NULL DEFAULT 2,
    points_3rd REAL NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    short_code TEXT NOT NULL DEFAULT '',
    reg_password_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    reg_no TEXT NOT NULL COLLATE NOCASE UNIQUE,
    team_id INTEGER NOT NULL,
    category_id INTEGER,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE RESTRICT,
    FOREIGN KEY (category_id) REFERENCES programme_categories(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS programmes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    category_id INTEGER,
    status TEXT NOT NULL DEFAULT 'upcoming'
        CHECK (status IN ('upcoming', 'live', 'completed')),
    event_date TEXT NOT NULL DEFAULT '',
    event_time TEXT NOT NULL DEFAULT '',
    venue TEXT NOT NULL DEFAULT '',
    scheduled_at TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (category_id) REFERENCES programme_categories(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS programme_participants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    programme_id INTEGER NOT NULL,
    candidate_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (programme_id) REFERENCES programmes(id) ON DELETE CASCADE,
    FOREIGN KEY (candidate_id) REFERENCES candidates(id) ON DELETE CASCADE,
    UNIQUE (programme_id, candidate_id)
);

CREATE TABLE IF NOT EXISTS programme_teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    programme_id INTEGER NOT NULL,
    team_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (programme_id) REFERENCES programmes(id) ON DELETE CASCADE,
    FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE CASCADE,
    UNIQUE (programme_id, team_id)
);

CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    programme_id INTEGER NOT NULL,
    candidate_id INTEGER,
    team_id INTEGER NOT NULL,
    position INTEGER NOT NULL CHECK (position >= 1 AND position <= 100),
    points REAL NOT NULL DEFAULT 0 CHECK (points >= 0),
    achievement_note TEXT NOT NULL DEFAULT '',
    is_published INTEGER NOT NULL DEFAULT 0 CHECK (is_published IN (0, 1)),
    published_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (programme_id) REFERENCES programmes(id) ON DELETE RESTRICT,
    FOREIGN KEY (candidate_id) REFERENCES candidates(id) ON DELETE RESTRICT,
    FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE RESTRICT,
    UNIQUE (programme_id, candidate_id)
);

CREATE TABLE IF NOT EXISTS gallery_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL UNIQUE,
    original_name TEXT NOT NULL DEFAULT '',
    caption TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS captain_slaps (
    slug TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    team_name TEXT NOT NULL,
    image_path TEXT NOT NULL,
    slap_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runner_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    player_name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    high_score INTEGER NOT NULL DEFAULT 0 CHECK (high_score >= 0),
    games_played INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_runner_highscore ON runner_scores(high_score DESC, updated_at ASC);

CREATE INDEX IF NOT EXISTS idx_gallery_created ON gallery_images(created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_candidates_team ON candidates(team_id);
CREATE INDEX IF NOT EXISTS idx_candidates_category ON candidates(category_id);
CREATE INDEX IF NOT EXISTS idx_programmes_category ON programmes(category_id);
CREATE INDEX IF NOT EXISTS idx_participants_programme ON programme_participants(programme_id);
CREATE INDEX IF NOT EXISTS idx_participants_candidate ON programme_participants(candidate_id);
CREATE INDEX IF NOT EXISTS idx_programme_teams_prog ON programme_teams(programme_id);
CREATE INDEX IF NOT EXISTS idx_programme_teams_team ON programme_teams(team_id);
CREATE INDEX IF NOT EXISTS idx_results_programme ON results(programme_id);
CREATE INDEX IF NOT EXISTS idx_results_candidate ON results(candidate_id);
CREATE INDEX IF NOT EXISTS idx_results_team ON results(team_id);
CREATE INDEX IF NOT EXISTS idx_results_published ON results(is_published, published_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_results_team_entry ON results(programme_id, team_id) WHERE candidate_id IS NULL;
"""


def init_db(db_path: Path) -> None:
    """Create schema and seed only admin auth/brand configuration (no sample event data)."""
    conn = _connect(db_path)
    try:
        conn.executescript(SCHEMA_SQL)

        # Safe incremental migration for existing databases
        cat_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(programme_categories)").fetchall()
        }
        if "entry_type" not in cat_cols:
            conn.execute(
                "ALTER TABLE programme_categories ADD COLUMN entry_type TEXT NOT NULL DEFAULT 'individual'"
            )
        if "max_per_team" not in cat_cols:
            conn.execute(
                "ALTER TABLE programme_categories ADD COLUMN max_per_team INTEGER NOT NULL DEFAULT 3"
            )
        if "points_1st" not in cat_cols:
            conn.execute(
                "ALTER TABLE programme_categories ADD COLUMN points_1st REAL NOT NULL DEFAULT 3"
            )
        if "points_2nd" not in cat_cols:
            conn.execute(
                "ALTER TABLE programme_categories ADD COLUMN points_2nd REAL NOT NULL DEFAULT 2"
            )
        if "points_3rd" not in cat_cols:
            conn.execute(
                "ALTER TABLE programme_categories ADD COLUMN points_3rd REAL NOT NULL DEFAULT 1"
            )

        prog_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(programmes)").fetchall()
        }
        if "event_date" not in prog_cols:
            conn.execute("ALTER TABLE programmes ADD COLUMN event_date TEXT NOT NULL DEFAULT ''")
        if "event_time" not in prog_cols:
            conn.execute("ALTER TABLE programmes ADD COLUMN event_time TEXT NOT NULL DEFAULT ''")

        team_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(teams)").fetchall()
        }
        if "reg_password_hash" not in team_cols:
            conn.execute("ALTER TABLE teams ADD COLUMN reg_password_hash TEXT NOT NULL DEFAULT ''")

        # Migrate results.candidate_id to nullable for Group/General team entries
        res_info = conn.execute("PRAGMA table_info(results)").fetchall()
        cand_col = next((r for r in res_info if r["name"] == "candidate_id"), None)
        if cand_col is not None and cand_col["notnull"] == 1:
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.execute(
                """
                CREATE TABLE results_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    programme_id INTEGER NOT NULL,
                    candidate_id INTEGER,
                    team_id INTEGER NOT NULL,
                    position INTEGER NOT NULL CHECK (position >= 1 AND position <= 100),
                    points REAL NOT NULL DEFAULT 0 CHECK (points >= 0),
                    achievement_note TEXT NOT NULL DEFAULT '',
                    is_published INTEGER NOT NULL DEFAULT 0 CHECK (is_published IN (0, 1)),
                    published_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (programme_id) REFERENCES programmes(id) ON DELETE RESTRICT,
                    FOREIGN KEY (candidate_id) REFERENCES candidates(id) ON DELETE RESTRICT,
                    FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE RESTRICT,
                    UNIQUE (programme_id, candidate_id)
                )
                """
            )
            conn.execute(
                """
                INSERT INTO results_new (
                    id, programme_id, candidate_id, team_id, position, points,
                    achievement_note, is_published, published_at, created_at, updated_at
                )
                SELECT
                    id, programme_id, candidate_id, team_id, position, points,
                    achievement_note, is_published, published_at, created_at, updated_at
                FROM results
                """
            )
            conn.execute("DROP TABLE results;")
            conn.execute("ALTER TABLE results_new RENAME TO results;")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_results_programme ON results(programme_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_results_candidate ON results(candidate_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_results_team ON results(team_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_results_published ON results(is_published, published_at DESC);")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_results_team_entry ON results(programme_id, team_id) WHERE candidate_id IS NULL;"
            )
            conn.execute("PRAGMA foreign_keys = ON;")

        now = utc_now_iso()

        existing_hash = conn.execute(
            "SELECT value FROM admin_settings WHERE key = ?", ("password_hash",)
        ).fetchone()
        if existing_hash is None:
            env_password = os.environ.get("ESPODIA_INITIAL_ADMIN_PASSWORD")
            pw_hash = (
                generate_password_hash(env_password, method="scrypt")
                if env_password
                else _DEFAULT_INITIAL_PASSWORD_HASH
            )
            conn.execute(
                "INSERT INTO admin_settings (key, value, updated_at) VALUES (?, ?, ?)",
                ("password_hash", pw_hash, now),
            )

        existing_version = conn.execute(
            "SELECT value FROM admin_settings WHERE key = ?", ("session_version",)
        ).fetchone()
        if existing_version is None:
            conn.execute(
                "INSERT INTO admin_settings (key, value, updated_at) VALUES (?, ?, ?)",
                ("session_version", "1", now),
            )

        for key, value in DEFAULT_EVENT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO admin_settings (key, value, updated_at) VALUES (?, ?, ?)",
                (key, value, now),
            )

        # Seed the 3 team captains for the playful clicker mini-game (counts persist across reloads)
        default_captains = [
            ("nizam", "Nizam", "Gladiators", "/static/img/captains/nizam.jpg"),
            ("shinas", "Shinas", "Dominators", "/static/img/captains/shinas.jpg"),
            ("nabhan", "Nabhan", "Titans", "/static/img/captains/nabhan.jpg"),
        ]
        for slug, dname, tname, ipath in default_captains:
            conn.execute(
                """
                INSERT OR IGNORE INTO captain_slaps (slug, display_name, team_name, image_path, slap_count, updated_at)
                VALUES (?, ?, ?, ?, 0, ?)
                """,
                (slug, dname, tname, ipath, now),
            )

        conn.commit()
    finally:
        conn.close()


def get_setting(key: str, default: str = "") -> str:
    row = get_db().execute(
        "SELECT value FROM admin_settings WHERE key = ?", (key,)
    ).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    now = utc_now_iso()
    db = get_db()
    db.execute(
        """
        INSERT INTO admin_settings (key, value, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (key, str(value), now),
    )


def get_public_settings() -> dict:
    db = get_db()
    rows = db.execute(
        "SELECT key, value FROM admin_settings WHERE key NOT IN ('password_hash', 'session_version')"
    ).fetchall()
    data = dict(DEFAULT_EVENT_SETTINGS)
    for row in rows:
        data[row["key"]] = row["value"]
    try:
        data["live_wall_refresh_seconds"] = max(
            5, min(120, int(data.get("live_wall_refresh_seconds", "10")))
        )
    except (TypeError, ValueError):
        data["live_wall_refresh_seconds"] = 10
    return data
