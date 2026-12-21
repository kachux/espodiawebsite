import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from flask import current_app, g
from werkzeug.security import generate_password_hash

try:
    import psycopg
except ImportError:  # pragma: no cover - optional when running SQLite-only locally
    psycopg = None  # type: ignore[assignment]

INTEGRITY_ERRORS: tuple[type[BaseException], ...] = (
    (sqlite3.IntegrityError, psycopg.IntegrityError)
    if psycopg is not None
    else (sqlite3.IntegrityError,)
)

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

DEFAULT_CAPTAINS = [
    ("nizam", "Nizam & Rashad", "Gladiators", "/static/img/captains/gladiators-captains.jpg"),
    ("nabhan", "Nabhan & Anas", "Titans", "/static/img/captains/titans-captains.jpg"),
    ("shinas", "Shinas & Farhan", "Dominators", "/static/img/captains/dominators-captains.jpg"),
]

_INSERT_OR_IGNORE_RE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", re.IGNORECASE)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_database_url(raw: str) -> str:
    url = (raw or "").strip()
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


def _translate_sql_for_pg(sql: str) -> str:
    """Convert SQLite-flavored DML (`INSERT OR IGNORE`, `?` placeholders) for PostgreSQL."""
    has_or_ignore = bool(_INSERT_OR_IGNORE_RE.match(sql))
    if has_or_ignore:
        sql = _INSERT_OR_IGNORE_RE.sub("INSERT INTO ", sql, count=1)

    out: list[str] = []
    in_single = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif not in_single and ch == "?":
            out.append("%s")
        elif ch == "%":
            out.append("%%")
        else:
            out.append(ch)
        i += 1

    translated = "".join(out)
    if has_or_ignore and "ON CONFLICT" not in translated.upper():
        stripped = translated.rstrip()
        if stripped.endswith(";"):
            translated = stripped[:-1] + " ON CONFLICT DO NOTHING;"
        else:
            translated = stripped + " ON CONFLICT DO NOTHING"
    return translated


class _CompatRow:
    """Row wrapper matching sqlite3.Row: supports row['col'], row[0], dict(row), and .get()."""

    __slots__ = ("_cols", "_vals", "_map")

    def __init__(self, cols: list[str], vals: tuple[Any, ...]):
        self._cols = cols
        self._vals = vals
        self._map = {col: vals[idx] for idx, col in enumerate(cols)}

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, (int, slice)):
            return self._vals[key]
        return self._map[key]

    def __contains__(self, key: object) -> bool:
        return key in self._map

    def __iter__(self):
        return iter(self._vals)

    def __len__(self) -> int:
        return len(self._vals)

    def keys(self) -> list[str]:
        return self._cols

    def get(self, key: str, default: Any = None) -> Any:
        return self._map.get(key, default)


class _PgCursor:
    def __init__(self, cur: Any):
        self._cur = cur
        self._cols = [d.name for d in cur.description] if cur.description else []
        self.rowcount = cur.rowcount
        self.lastrowid = None

    def fetchone(self) -> Optional[_CompatRow]:
        row = self._cur.fetchone()
        if row is None:
            return None
        return _CompatRow(self._cols, tuple(row))

    def fetchall(self) -> list[_CompatRow]:
        rows = self._cur.fetchall()
        if not rows:
            return []
        cols = self._cols
        return [_CompatRow(cols, tuple(r)) for r in rows]


class _PgConnection:
    """Thin compatibility adapter so PostgreSQL connections mirror sqlite3.Connection."""

    is_postgres = True

    def __init__(self, raw_conn: Any):
        self._conn = raw_conn

    def execute(self, sql: str, params: Any = None) -> _PgCursor:
        pg_sql = _translate_sql_for_pg(sql)
        cur = self._conn.cursor()
        if params is None:
            cur.execute(pg_sql)
        else:
            cur.execute(pg_sql, tuple(params))
        return _PgCursor(cur)

    def executemany(self, sql: str, seq_of_params: Iterable[Any]) -> None:
        pg_sql = _translate_sql_for_pg(sql)
        cur = self._conn.cursor()
        cur.executemany(pg_sql, [tuple(p) for p in seq_of_params])

    def executescript(self, script: str) -> None:
        cur = self._conn.cursor()
        for statement in script.split(";"):
            stmt = statement.strip()
            if stmt:
                cur.execute(stmt)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def _connect_sqlite(db_path: Path) -> sqlite3.Connection:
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


def _connect_postgres(database_url: str) -> _PgConnection:
    if psycopg is None:
        raise RuntimeError(
            "DATABASE_URL is set, but 'psycopg' is not installed. Run: pip install \"psycopg[binary]>=3.2,<4\""
        )
    raw = psycopg.connect(database_url, connect_timeout=10)
    return _PgConnection(raw)


def _active_database_url() -> str:
    return normalize_database_url(str(current_app.config.get("DATABASE_URL") or ""))


def is_postgres(conn: Any) -> bool:
    return bool(getattr(conn, "is_postgres", False))


def insert_returning_id(db: Any, sql: str, params: Iterable[Any]) -> int:
    """Execute an INSERT statement and return the newly created primary key ID on both backends."""
    if is_postgres(db):
        clean_sql = sql.rstrip().rstrip(";")
        if "RETURNING" not in clean_sql.upper():
            clean_sql = f"{clean_sql} RETURNING id"
        row = db.execute(clean_sql, tuple(params)).fetchone()
        return int(row[0]) if row is not None else 0
    cur = db.execute(sql, tuple(params))
    return int(cur.lastrowid)


def get_db() -> Any:
    if "db" not in g:
        db_url = _active_database_url()
        if db_url:
            g.db = _connect_postgres(db_url)
        else:
            g.db = _connect_sqlite(Path(current_app.config["DATABASE_PATH"]))
    return g.db


def close_db(_error: Optional[BaseException] = None) -> None:
    db = g.pop("db", None)
    if db is not None:
        try:
            db.close()
        except Exception:
            pass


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
    max_per_team INTEGER,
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


def _load_postgres_schema_sql() -> str:
    schema_path = Path(__file__).resolve().parent / "database" / "schema_postgres.sql"
    return schema_path.read_text(encoding="utf-8")


def _seed_defaults(conn: Any) -> None:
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
            "INSERT OR IGNORE INTO admin_settings (key, value, updated_at) VALUES (?, ?, ?)",
            ("password_hash", pw_hash, now),
        )

    existing_version = conn.execute(
        "SELECT value FROM admin_settings WHERE key = ?", ("session_version",)
    ).fetchone()
    if existing_version is None:
        conn.execute(
            "INSERT OR IGNORE INTO admin_settings (key, value, updated_at) VALUES (?, ?, ?)",
            ("session_version", "1", now),
        )

    for key, value in DEFAULT_EVENT_SETTINGS.items():
        conn.execute(
            "INSERT OR IGNORE INTO admin_settings (key, value, updated_at) VALUES (?, ?, ?)",
            (key, value, now),
        )

    for slug, dname, tname, ipath in DEFAULT_CAPTAINS:
        conn.execute(
            """
            INSERT INTO captain_slaps (slug, display_name, team_name, image_path, slap_count, updated_at)
            VALUES (?, ?, ?, ?, 0, ?)
            ON CONFLICT(slug) DO UPDATE SET
                display_name = excluded.display_name,
                team_name = excluded.team_name,
                image_path = excluded.image_path
            """,
            (slug, dname, tname, ipath, now),
        )


def _init_postgres(database_url: str) -> None:
    conn = _connect_postgres(database_url)
    try:
        conn.executescript(_load_postgres_schema_sql())
        conn.execute("ALTER TABLE programmes ADD COLUMN IF NOT EXISTS max_per_team INTEGER")
        _seed_defaults(conn)
        conn.commit()
    finally:
        conn.close()


def _init_sqlite(db_path: Path) -> None:
    conn = _connect_sqlite(db_path)
    try:
        conn.executescript(SCHEMA_SQL)

        # Safe incremental migration for existing SQLite databases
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
        if "max_per_team" not in prog_cols:
            conn.execute("ALTER TABLE programmes ADD COLUMN max_per_team INTEGER")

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

        _seed_defaults(conn)
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path, database_url: str = "") -> None:
    """Create schema and seed only admin auth/brand configuration (no sample event data)."""
    pg_url = normalize_database_url(database_url)
    if pg_url:
        _init_postgres(pg_url)
    else:
        _init_sqlite(db_path)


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
