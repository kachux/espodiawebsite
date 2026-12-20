-- ESPODIA 2K26 — Production PostgreSQL Schema (Neon / Supabase / Render / Railway)
-- Compatible with database.py's dual SQLite + PostgreSQL layer.

CREATE TABLE IF NOT EXISTS admin_settings (
    id BIGSERIAL PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS programme_categories (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    entry_type TEXT NOT NULL DEFAULT 'individual'
        CHECK (entry_type IN ('individual', 'team')),
    max_per_team INTEGER NOT NULL DEFAULT 3,
    points_1st DOUBLE PRECISION NOT NULL DEFAULT 3,
    points_2nd DOUBLE PRECISION NOT NULL DEFAULT 2,
    points_3rd DOUBLE PRECISION NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_name_lower ON programme_categories (LOWER(name));

CREATE TABLE IF NOT EXISTS teams (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    short_code TEXT NOT NULL DEFAULT '',
    reg_password_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_teams_name_lower ON teams (LOWER(name));

CREATE TABLE IF NOT EXISTS candidates (
    id BIGSERIAL PRIMARY KEY,
    full_name TEXT NOT NULL,
    reg_no TEXT NOT NULL,
    team_id BIGINT NOT NULL REFERENCES teams(id) ON DELETE RESTRICT,
    category_id BIGINT REFERENCES programme_categories(id) ON DELETE SET NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_candidates_reg_no_lower ON candidates (LOWER(reg_no));

CREATE TABLE IF NOT EXISTS programmes (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    category_id BIGINT REFERENCES programme_categories(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'upcoming'
        CHECK (status IN ('upcoming', 'live', 'completed')),
    event_date TEXT NOT NULL DEFAULT '',
    event_time TEXT NOT NULL DEFAULT '',
    venue TEXT NOT NULL DEFAULT '',
    scheduled_at TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    max_per_team INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS programme_participants (
    id BIGSERIAL PRIMARY KEY,
    programme_id BIGINT NOT NULL REFERENCES programmes(id) ON DELETE CASCADE,
    candidate_id BIGINT NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    UNIQUE (programme_id, candidate_id)
);

CREATE TABLE IF NOT EXISTS programme_teams (
    id BIGSERIAL PRIMARY KEY,
    programme_id BIGINT NOT NULL REFERENCES programmes(id) ON DELETE CASCADE,
    team_id BIGINT NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    UNIQUE (programme_id, team_id)
);

CREATE TABLE IF NOT EXISTS results (
    id BIGSERIAL PRIMARY KEY,
    programme_id BIGINT NOT NULL REFERENCES programmes(id) ON DELETE RESTRICT,
    candidate_id BIGINT REFERENCES candidates(id) ON DELETE RESTRICT,
    team_id BIGINT NOT NULL REFERENCES teams(id) ON DELETE RESTRICT,
    position INTEGER NOT NULL CHECK (position >= 1 AND position <= 100),
    points DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (points >= 0),
    achievement_note TEXT NOT NULL DEFAULT '',
    is_published INTEGER NOT NULL DEFAULT 0 CHECK (is_published IN (0, 1)),
    published_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (programme_id, candidate_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_results_team_entry ON results(programme_id, team_id) WHERE candidate_id IS NULL;

CREATE TABLE IF NOT EXISTS gallery_images (
    id BIGSERIAL PRIMARY KEY,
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
    id BIGSERIAL PRIMARY KEY,
    player_name TEXT NOT NULL,
    high_score INTEGER NOT NULL DEFAULT 0 CHECK (high_score >= 0),
    games_played INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_runner_player_name_lower ON runner_scores (LOWER(player_name));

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
