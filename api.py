import uuid
from pathlib import Path
from typing import Any, Optional

from flask import Blueprint, current_app, jsonify, request
from werkzeug.utils import secure_filename

from werkzeug.security import check_password_hash, generate_password_hash

from ai_assistant import ask_espodia_ai, is_ai_rate_limited
from auth import (
    admin_api_required,
    change_admin_password,
    clear_failed_attempts,
    find_team_by_password,
    get_or_create_csrf_token,
    is_rate_limited,
    login_admin_session,
    login_team_session,
    logout_admin_session,
    logout_team_session,
    record_failed_attempt,
    team_api_required,
    verify_admin_password,
)
from database import (
    DEFAULT_EVENT_SETTINGS,
    INTEGRITY_ERRORS,
    get_db,
    get_public_settings,
    insert_returning_id,
    is_postgres,
    set_setting,
    utc_now_iso,
)
from services import (
    format_schedule,
    get_candidate_detail,
    get_candidates,
    get_categories,
    get_gallery_images,
    get_grouped_results,
    get_leaderboard,
    get_live_wall,
    get_programme_participants,
    get_programme_teams,
    get_programmes_with_stats,
    get_results,
    get_stats,
    get_teams_with_stats,
    get_top_performers,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _clean_text(value: Any, max_len: int = 200) -> str:
    return str(value or "").strip()[:max_len]


def _parse_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        num = float(value)
        if num != num or num in (float("inf"), float("-inf")):
            return None
        return num
    except (TypeError, ValueError):
        return None


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------------------
# PUBLIC READ ENDPOINTS (published results only; zero private/auth leaks)
# ---------------------------------------------------------------------------


@api_bp.get("/health")
def health_check():
    """Lightweight health and database connectivity check."""
    try:
        db = get_db()
        db.execute("SELECT 1").fetchone()
        return jsonify(
            {
                "ok": True,
                "database": "postgresql" if is_postgres(db) else "sqlite",
                "serverless_runtime": bool(current_app.config.get("IS_SERVERLESS_RUNTIME")),
            }
        )
    except Exception as exc:
        current_app.logger.exception("Health check failed: %s", exc)
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "Database connection unavailable.",
                    "detail": str(exc),
                }
            ),
            503,
        )


@api_bp.get("/public/overview")
def public_overview():
    return jsonify(
        {
            "settings": get_public_settings(),
            "stats": get_stats(include_drafts=False),
            "live_wall": get_live_wall(10),
            "result_groups": get_grouped_results(published_only=True)[:10],
            "leaderboard": get_leaderboard(),
            "top_performers": get_top_performers(6),
        }
    )


@api_bp.get("/public/live-wall")
def public_live_wall():
    return jsonify(
        {
            "results": get_live_wall(10),
            "result_groups": get_grouped_results()[:10],
            "gallery": get_gallery_images(5),
            "leaderboard": get_leaderboard(),
            "top_performers": get_top_performers(10),
            "stats": get_stats(include_drafts=False),
            "updated_at": utc_now_iso(),
        }
    )


@api_bp.get("/public/gallery")
def public_gallery():
    limit = _parse_int(request.args.get("limit"))
    return jsonify(
        {
            "images": get_gallery_images(limit),
            "total": len(get_gallery_images()),
        }
    )


@api_bp.post("/public/ai/chat")
def public_ai_chat():
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    client_ip = forwarded or request.remote_addr or "unknown"
    if is_ai_rate_limited(client_ip):
        return jsonify({"error": "Too many messages. Please wait a moment and try again."}), 429

    data = _json_body()
    message = _clean_text(data.get("message"), 500)
    if not message:
        return jsonify({"error": "Please enter a question about ESPODIA 2K26."}), 400

    history = data.get("history") if isinstance(data.get("history"), list) else []
    ok, reply = ask_espodia_ai(message, history)
    if not ok:
        return jsonify({"error": reply}), 502
    return jsonify({"ok": True, "reply": reply})


# ---------------------------------------------------------------------------
# PUBLIC FUN MINI-GAME: SLAP THE LEADERS (atomic persistent counters)
# ---------------------------------------------------------------------------


def _get_captain_slaps_rows() -> list[dict]:
    rows = get_db().execute(
        """
        SELECT slug, display_name, team_name, image_path, slap_count, updated_at
        FROM captain_slaps
        ORDER BY CASE slug WHEN 'nizam' THEN 1 WHEN 'shinas' THEN 2 WHEN 'nabhan' THEN 3 ELSE 4 END ASC
        """
    ).fetchall()
    return [dict(r) for r in rows]


@api_bp.get("/public/slap-game")
def public_slap_game_get():
    return jsonify({"captains": _get_captain_slaps_rows()})


@api_bp.post("/public/slap-game/<string:slug>")
def public_slap_game_hit(slug: str):
    clean_slug = _clean_text(slug, 32).lower()
    db = get_db()
    existing = db.execute(
        "SELECT slug FROM captain_slaps WHERE slug = ?", (clean_slug,)
    ).fetchone()
    if not existing:
        return jsonify({"error": "Captain not found."}), 404

    now = utc_now_iso()
    db.execute(
        "UPDATE captain_slaps SET slap_count = slap_count + 1, updated_at = ? WHERE slug = ?",
        (now, clean_slug),
    )
    db.commit()
    captains = _get_captain_slaps_rows()
    updated = next((c for c in captains if c["slug"] == clean_slug), None)
    return jsonify({"ok": True, "captain": updated, "captains": captains})


# ---------------------------------------------------------------------------
# PUBLIC 3D RUNNER GAME (ESPODIA RUN) — LEADERBOARD & HIGH SCORES
# ---------------------------------------------------------------------------


def _build_runner_leaderboard() -> dict:
    db = get_db()
    rows = db.execute(
        """
        SELECT id, player_name, high_score, games_played, updated_at
        FROM runner_scores
        ORDER BY high_score DESC, updated_at ASC
        LIMIT 50
        """
    ).fetchall()
    summary = db.execute(
        """
        SELECT
            COALESCE(MAX(high_score), 0) AS top_high_score,
            COALESCE(SUM(high_score), 0) AS total_all_high_scores,
            COUNT(*) AS total_players,
            COALESCE(SUM(games_played), 0) AS total_runs
        FROM runner_scores
        """
    ).fetchone()

    leaderboard = [
        {
            "rank": idx,
            "player_name": r["player_name"],
            "high_score": int(r["high_score"]),
            "games_played": int(r["games_played"]),
            "updated_at": r["updated_at"],
        }
        for idx, r in enumerate(rows, start=1)
    ]
    return {
        "leaderboard": leaderboard,
        "top_high_score": int(summary["top_high_score"] or 0),
        "total_all_high_scores": int(summary["total_all_high_scores"] or 0),
        "total_players": int(summary["total_players"] or 0),
        "total_runs": int(summary["total_runs"] or 0),
    }


@api_bp.get("/public/runner-game")
def public_runner_game_get():
    return jsonify(_build_runner_leaderboard())


@api_bp.post("/public/runner-game/score")
def public_runner_game_submit():
    data = _json_body()
    player_name = _clean_text(data.get("player_name"), 36)
    score = _parse_int(data.get("score"))

    if not player_name:
        return jsonify({"error": "Please enter your name to save your score."}), 400
    if score is None or score < 0 or score > 500000:
        return jsonify({"error": "Invalid score value."}), 400

    db = get_db()
    now = utc_now_iso()
    existing = db.execute(
        "SELECT id, high_score, games_played FROM runner_scores WHERE LOWER(player_name) = LOWER(?)",
        (player_name,),
    ).fetchone()

    is_new_best = False
    if existing:
        new_high = max(int(existing["high_score"]), score)
        is_new_best = score > int(existing["high_score"])
        db.execute(
            """
            UPDATE runner_scores
            SET high_score = ?, games_played = games_played + 1, updated_at = ?
            WHERE id = ?
            """,
            (new_high, now, existing["id"]),
        )
        player_best = new_high
    else:
        is_new_best = score > 0
        db.execute(
            """
            INSERT INTO runner_scores (player_name, high_score, games_played, updated_at)
            VALUES (?, ?, 1, ?)
            """,
            (player_name, score, now),
        )
        player_best = score

    db.commit()
    payload = _build_runner_leaderboard()
    payload.update(
        {
            "ok": True,
            "player_name": player_name,
            "player_best": player_best,
            "is_new_best": is_new_best,
        }
    )
    return jsonify(payload)


@api_bp.get("/public/results")
def public_results():
    programme_id = _parse_int(request.args.get("programme_id"))
    category_id = _parse_int(request.args.get("category_id"))
    team_id = _parse_int(request.args.get("team_id"))
    position = _parse_int(request.args.get("position"))
    search = _clean_text(request.args.get("q"), 120)

    return jsonify(
        {
            "groups": get_grouped_results(
                programme_id=programme_id,
                category_id=category_id,
                team_id=team_id,
                position=position,
                search=search,
            ),
            "filters": {
                "programmes": [
                    {"id": p["id"], "name": p["name"], "category_id": p["category_id"]}
                    for p in get_programmes_with_stats()
                    if p["published_count"] > 0
                ],
                "categories": get_categories(),
                "teams": [
                    {"id": t["id"], "name": t["name"]} for t in get_teams_with_stats()
                ],
            },
        }
    )


@api_bp.get("/public/candidates")
def public_candidates():
    search = _clean_text(request.args.get("q"), 120)
    team_id = _parse_int(request.args.get("team_id"))
    category_id = _parse_int(request.args.get("category_id"))
    return jsonify(
        {
            "candidates": get_candidates(
                search=search, team_id=team_id, category_id=category_id
            ),
            "filters": {
                "teams": [
                    {"id": t["id"], "name": t["name"]} for t in get_teams_with_stats()
                ],
                "categories": get_categories(),
            },
        }
    )


@api_bp.get("/public/candidates/<int:candidate_id>")
def public_candidate_detail(candidate_id: int):
    detail = get_candidate_detail(candidate_id)
    if not detail:
        return jsonify({"error": "Candidate not found."}), 404
    return jsonify({"candidate": detail})


@api_bp.get("/public/leaderboard")
def public_leaderboard():
    return jsonify(
        {
            "leaderboard": get_leaderboard(),
            "top_performers": get_top_performers(12),
            "stats": get_stats(include_drafts=False),
            "updated_at": utc_now_iso(),
        }
    )


# ---------------------------------------------------------------------------
# TEAM CAPTAIN REGISTRATION PORTAL API (strictly scoped to authenticated team)
# ---------------------------------------------------------------------------


def _build_team_portal_payload(team: dict) -> dict:
    db = get_db()
    tid = int(team["id"])

    # Strictly return ONLY this team's own candidates
    cand_rows = db.execute(
        """
        SELECT id, full_name, reg_no, notes
        FROM candidates
        WHERE team_id = ?
        ORDER BY reg_no ASC, full_name ASC
        """,
        (tid,),
    ).fetchall()
    candidates = [dict(r) for r in cand_rows]

    # Show ONLY Individual & Group programmes (General team-wide events excluded)
    prog_rows = db.execute(
        """
        SELECT
            p.id,
            p.name,
            p.category_id,
            COALESCE(pc.name, 'Individual') AS category_name,
            COALESCE(pc.entry_type, 'individual') AS entry_type,
            COALESCE(
                p.max_per_team,
                CASE WHEN LOWER(COALESCE(pc.name, '')) = 'group' THEN 3 ELSE COALESCE(pc.max_per_team, 3) END
            ) AS max_per_team,
            COALESCE(pc.points_1st, 3) AS points_1st,
            COALESCE(pc.points_2nd, 2) AS points_2nd,
            COALESCE(pc.points_3rd, 1) AS points_3rd,
            p.status,
            p.event_date,
            p.event_time,
            p.venue,
            p.scheduled_at
        FROM programmes p
        LEFT JOIN programme_categories pc ON pc.id = p.category_id
        WHERE LOWER(COALESCE(pc.name, 'Individual')) IN ('individual', 'group')
        ORDER BY
            CASE LOWER(COALESCE(pc.name, 'Individual'))
                WHEN 'individual' THEN 1
                WHEN 'group' THEN 2
                ELSE 3
            END ASC,
            p.id ASC
        """
    ).fetchall()

    # Map ONLY this team's registered candidates per programme
    reg_rows = db.execute(
        """
        SELECT pp.programme_id, c.id AS candidate_id, c.full_name, c.reg_no
        FROM programme_participants pp
        INNER JOIN candidates c ON c.id = pp.candidate_id
        WHERE c.team_id = ?
        ORDER BY c.reg_no ASC
        """,
        (tid,),
    ).fetchall()
    reg_map: dict[int, list[dict]] = {}
    for rr in reg_rows:
        reg_map.setdefault(rr["programme_id"], []).append(
            {
                "id": rr["candidate_id"],
                "full_name": rr["full_name"],
                "reg_no": rr["reg_no"],
            }
        )

    programmes = []
    for p in prog_rows:
        pid = p["id"]
        is_group = (p["category_name"] or "").lower() == "group"
        my_selected = reg_map.get(pid, [])
        programmes.append(
            {
                "id": pid,
                "name": p["name"],
                "category_name": p["category_name"],
                "is_group": is_group,
                "max_per_team": int(p["max_per_team"] or 3),
                "points_1st": int(p["points_1st"]) if float(p["points_1st"]).is_integer() else p["points_1st"],
                "points_2nd": int(p["points_2nd"]) if float(p["points_2nd"]).is_integer() else p["points_2nd"],
                "points_3rd": int(p["points_3rd"]) if float(p["points_3rd"]).is_integer() else p["points_3rd"],
                "status": p["status"],
                "schedule_display": format_schedule(p["event_date"], p["event_time"], p["scheduled_at"]),
                "venue": p["venue"] or "",
                "selected_candidates": my_selected,
                "selected_ids": [x["id"] for x in my_selected],
            }
        )

    return {
        "team": team,
        "candidates": candidates,
        "programmes": programmes,
    }


@api_bp.post("/team/login")
def team_login():
    if is_rate_limited():
        return jsonify({"error": "Too many failed attempts. Please wait a few minutes and try again."}), 429

    data = _json_body()
    password = str(data.get("password") or "").strip()
    if not password:
        return jsonify({"error": "Please enter your team password."}), 400

    team = find_team_by_password(password)
    if not team:
        record_failed_attempt()
        return jsonify({"error": "Invalid team password."}), 401

    clear_failed_attempts()
    csrf = login_team_session(team)
    return jsonify({"ok": True, "team": team, "csrf_token": csrf, "redirect": "/register/portal"})


@api_bp.post("/team/logout")
def team_logout():
    logout_team_session()
    return jsonify({"ok": True, "redirect": "/register"})


@api_bp.get("/team/portal")
@team_api_required
def team_portal_data(team: dict):
    return jsonify(_build_team_portal_payload(team))


@api_bp.put("/team/programmes/<int:programme_id>/participants")
@team_api_required
def team_save_programme_participants(team: dict, programme_id: int):
    data = _json_body()
    raw_ids = data.get("candidate_ids")
    if not isinstance(raw_ids, list):
        return jsonify({"error": "candidate_ids list is required."}), 400

    db = get_db()
    prog = db.execute(
        """
        SELECT
            p.id,
            p.name,
            COALESCE(pc.name, 'Individual') AS category_name,
            COALESCE(
                p.max_per_team,
                CASE WHEN LOWER(COALESCE(pc.name, '')) = 'group' THEN 3 ELSE COALESCE(pc.max_per_team, 3) END
            ) AS max_per_team
        FROM programmes p
        LEFT JOIN programme_categories pc ON pc.id = p.category_id
        WHERE p.id = ?
        """,
        (programme_id,),
    ).fetchone()
    if not prog:
        return jsonify({"error": "Programme not found."}), 404

    if (prog["category_name"] or "").lower() not in ("individual", "group"):
        return jsonify({"error": "Registration is only open for Individual and Group programmes."}), 400

    # Deduplicate candidate IDs
    clean_ids: list[int] = []
    seen = set()
    for val in raw_ids:
        cid = _parse_int(val)
        if cid is not None and cid not in seen:
            seen.add(cid)
            clean_ids.append(cid)

    # Strictly enforce programme's max candidates per team (e.g. 5 for Marathon, 3 default)
    max_per_team = int(prog["max_per_team"] or 3)
    if max_per_team > 0 and len(clean_ids) > max_per_team:
        return jsonify({"error": f"You can select a maximum of {max_per_team} candidates for {prog['name']}."}), 400

    tid = int(team["id"])
    if clean_ids:
        ph = ",".join("?" for _ in clean_ids)
        rows = db.execute(
            f"SELECT id, team_id FROM candidates WHERE id IN ({ph})", clean_ids
        ).fetchall()
        if len(rows) != len(clean_ids):
            return jsonify({"error": "One or more selected candidates do not exist."}), 400
        for row in rows:
            if int(row["team_id"]) != tid:
                return jsonify({"error": "You can only register candidates from your own team."}), 403

    # Replace ONLY this team's registrations on this programme (preserve other teams!)
    now = utc_now_iso()
    db.execute(
        """
        DELETE FROM programme_participants
        WHERE programme_id = ?
          AND candidate_id IN (SELECT id FROM candidates WHERE team_id = ?)
        """,
        (programme_id, tid),
    )
    if clean_ids:
        db.executemany(
            "INSERT OR IGNORE INTO programme_participants (programme_id, candidate_id, created_at) VALUES (?, ?, ?)",
            [(programme_id, cid, now) for cid in clean_ids],
        )
    db.commit()

    payload = _build_team_portal_payload(team)
    payload["ok"] = True
    payload["programme_name"] = prog["name"]
    payload["saved_count"] = len(clean_ids)
    return jsonify(payload)


# ---------------------------------------------------------------------------
# ADMIN AUTH ENDPOINTS
# ---------------------------------------------------------------------------


@api_bp.post("/admin/login")
def admin_login():
    if is_rate_limited():
        return (
            jsonify(
                {
                    "error": "Too many failed attempts. Please wait a few minutes and try again."
                }
            ),
            429,
        )

    data = _json_body()
    password = str(data.get("password") or "")
    if not password:
        return jsonify({"error": "Password is required."}), 400

    if not verify_admin_password(password):
        record_failed_attempt()
        return jsonify({"error": "Invalid password."}), 401

    clear_failed_attempts()
    csrf_token = login_admin_session()
    return jsonify({"ok": True, "csrf_token": csrf_token, "redirect": "/admin"})


@api_bp.post("/admin/logout")
@admin_api_required
def admin_logout():
    logout_admin_session()
    return jsonify({"ok": True, "redirect": "/admin/login"})


@api_bp.post("/admin/change-password")
@admin_api_required
def admin_change_password():
    data = _json_body()
    current_password = str(data.get("current_password") or "")
    new_password = str(data.get("new_password") or "")
    confirm_password = str(data.get("confirm_password") or "")

    if not current_password or not new_password or not confirm_password:
        return jsonify({"error": "All password fields are required."}), 400
    if new_password != confirm_password:
        return jsonify({"error": "New password and confirmation do not match."}), 400

    ok, message = change_admin_password(current_password, new_password)
    if not ok:
        return jsonify({"error": message}), 400
    return jsonify(
        {
            "ok": True,
            "message": message,
            "csrf_token": get_or_create_csrf_token(),
        }
    )


# ---------------------------------------------------------------------------
# ADMIN OVERVIEW & SETTINGS
# ---------------------------------------------------------------------------


@api_bp.get("/admin/overview")
@admin_api_required
def admin_overview():
    return jsonify(
        {
            "stats": get_stats(include_drafts=True),
            "settings": get_public_settings(),
            "recent_results": get_results(published_only=False)[:8],
            "recent_groups": get_grouped_results(published_only=False)[:6],
            "leaderboard": get_leaderboard(include_drafts=True),
            "leaderboard_public": get_leaderboard(include_drafts=False),
            "teams": get_teams_with_stats(include_drafts=True),
            "live_wall": get_live_wall(10),
        }
    )


@api_bp.get("/admin/settings")
@admin_api_required
def admin_get_settings():
    return jsonify(
        {
            "settings": get_public_settings(),
            "categories": get_categories(),
        }
    )


@api_bp.put("/admin/settings")
@admin_api_required
def admin_update_settings():
    data = _json_body()
    allowed = {
        "event_name": 40,
        "event_year": 16,
        "event_label": 60,
        "event_tagline": 80,
        "event_description": 200,
        "event_venue": 120,
    }
    db = get_db()
    for key, max_len in allowed.items():
        if key in data:
            val = _clean_text(data[key], max_len)
            if key in ("event_name", "event_year") and not val:
                return jsonify({"error": f"{key.replace('_', ' ').title()} cannot be empty."}), 400
            set_setting(key, val)

    if "live_wall_refresh_seconds" in data:
        secs = _parse_int(data["live_wall_refresh_seconds"])
        if secs is None or secs < 5 or secs > 120:
            return jsonify({"error": "Refresh interval must be between 5 and 120 seconds."}), 400
        set_setting("live_wall_refresh_seconds", str(secs))

    db.commit()
    return jsonify({"ok": True, "settings": get_public_settings()})


# ---------------------------------------------------------------------------
# ADMIN PROGRAMME CATEGORIES CRUD
# ---------------------------------------------------------------------------


@api_bp.get("/admin/categories")
@admin_api_required
def admin_list_categories():
    return jsonify({"categories": get_categories()})


@api_bp.post("/admin/categories")
@admin_api_required
def admin_create_category():
    data = _json_body()
    name = _clean_text(data.get("name"), 80)
    description = _clean_text(data.get("description"), 240)
    entry_type = _clean_text(data.get("entry_type"), 20).lower() or "individual"
    if entry_type not in ("individual", "team"):
        return jsonify({"error": "Entry type must be 'individual' or 'team'."}), 400
    max_per_team = _parse_int(data.get("max_per_team"))
    if max_per_team is None or max_per_team < 0:
        max_per_team = 1 if entry_type == "team" else 3
    p1 = _parse_float(data.get("points_1st"))
    p2 = _parse_float(data.get("points_2nd"))
    p3 = _parse_float(data.get("points_3rd"))
    p1 = 3.0 if p1 is None else max(0.0, p1)
    p2 = 2.0 if p2 is None else max(0.0, p2)
    p3 = 1.0 if p3 is None else max(0.0, p3)
    if not name:
        return jsonify({"error": "Category name is required."}), 400

    db = get_db()
    try:
        new_id = insert_returning_id(
            db,
            """
            INSERT INTO programme_categories (name, description, entry_type, max_per_team, points_1st, points_2nd, points_3rd, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (name, description, entry_type, max_per_team, p1, p2, p3, utc_now_iso()),
        )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        return jsonify({"error": "A category with this name already exists."}), 409

    return jsonify({"ok": True, "id": new_id, "categories": get_categories()}), 201


@api_bp.put("/admin/categories/<int:category_id>")
@admin_api_required
def admin_update_category(category_id: int):
    data = _json_body()
    name = _clean_text(data.get("name"), 80)
    description = _clean_text(data.get("description"), 240)
    if not name:
        return jsonify({"error": "Category name is required."}), 400

    db = get_db()
    existing = db.execute(
        "SELECT * FROM programme_categories WHERE id = ?", (category_id,)
    ).fetchone()
    if not existing:
        return jsonify({"error": "Category not found."}), 404

    entry_type = _clean_text(data.get("entry_type"), 20).lower() or existing["entry_type"]
    if entry_type not in ("individual", "team"):
        return jsonify({"error": "Entry type must be 'individual' or 'team'."}), 400
    max_per_team = _parse_int(data.get("max_per_team"))
    if max_per_team is None:
        max_per_team = existing["max_per_team"]
    p1 = _parse_float(data.get("points_1st"))
    p2 = _parse_float(data.get("points_2nd"))
    p3 = _parse_float(data.get("points_3rd"))
    p1 = existing["points_1st"] if p1 is None else max(0.0, p1)
    p2 = existing["points_2nd"] if p2 is None else max(0.0, p2)
    p3 = existing["points_3rd"] if p3 is None else max(0.0, p3)

    try:
        db.execute(
            """
            UPDATE programme_categories
            SET name = ?, description = ?, entry_type = ?, max_per_team = ?, points_1st = ?, points_2nd = ?, points_3rd = ?
            WHERE id = ?
            """,
            (name, description, entry_type, max(0, max_per_team), p1, p2, p3, category_id),
        )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        return jsonify({"error": "Another category already uses this name."}), 409

    return jsonify({"ok": True, "categories": get_categories()})


@api_bp.delete("/admin/categories/<int:category_id>")
@admin_api_required
def admin_delete_category(category_id: int):
    db = get_db()
    existing = db.execute(
        "SELECT id FROM programme_categories WHERE id = ?", (category_id,)
    ).fetchone()
    if not existing:
        return jsonify({"error": "Category not found."}), 404

    db.execute("DELETE FROM programme_categories WHERE id = ?", (category_id,))
    db.commit()
    return jsonify({"ok": True, "categories": get_categories()})


# ---------------------------------------------------------------------------
# ADMIN TEAMS CRUD
# ---------------------------------------------------------------------------


@api_bp.get("/admin/teams")
@admin_api_required
def admin_list_teams():
    return jsonify({"teams": get_teams_with_stats(include_drafts=True)})


@api_bp.post("/admin/teams")
@admin_api_required
def admin_create_team():
    data = _json_body()
    name = _clean_text(data.get("name"), 80)
    short_code = _clean_text(data.get("short_code"), 10).upper()
    if not name:
        return jsonify({"error": "Team name is required."}), 400

    now = utc_now_iso()
    db = get_db()
    try:
        new_id = insert_returning_id(
            db,
            "INSERT INTO teams (name, short_code, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (name, short_code, now, now),
        )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        return jsonify({"error": "A team with this name already exists."}), 409

    return jsonify({"ok": True, "id": new_id, "teams": get_teams_with_stats(include_drafts=True)}), 201


@api_bp.put("/admin/teams/<int:team_id>")
@admin_api_required
def admin_update_team(team_id: int):
    data = _json_body()
    name = _clean_text(data.get("name"), 80)
    short_code = _clean_text(data.get("short_code"), 10).upper()
    if not name:
        return jsonify({"error": "Team name is required."}), 400

    db = get_db()
    if not db.execute("SELECT id FROM teams WHERE id = ?", (team_id,)).fetchone():
        return jsonify({"error": "Team not found."}), 404

    try:
        db.execute(
            "UPDATE teams SET name = ?, short_code = ?, updated_at = ? WHERE id = ?",
            (name, short_code, utc_now_iso(), team_id),
        )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        return jsonify({"error": "Another team already uses this name."}), 409

    return jsonify({"ok": True, "teams": get_teams_with_stats(include_drafts=True)})


@api_bp.put("/admin/teams/<int:team_id>/password")
@admin_api_required
def admin_update_team_password(team_id: int):
    data = _json_body()
    new_password = str(data.get("new_password") or "").strip()
    confirm_password = str(data.get("confirm_password") or "").strip()

    if len(new_password) < 4:
        return jsonify({"error": "Team registration password must be at least 4 characters long."}), 400
    if len(new_password) > 128:
        return jsonify({"error": "Team registration password must be 128 characters or fewer."}), 400
    if confirm_password and new_password != confirm_password:
        return jsonify({"error": "New password and confirmation do not match."}), 400

    db = get_db()
    target = db.execute("SELECT id, name FROM teams WHERE id = ?", (team_id,)).fetchone()
    if not target:
        return jsonify({"error": "Team not found."}), 404

    # Prevent two teams from sharing the exact same login password
    others = db.execute(
        "SELECT name, reg_password_hash FROM teams WHERE id != ? AND reg_password_hash != ''",
        (team_id,),
    ).fetchall()
    for other in others:
        if check_password_hash(other["reg_password_hash"], new_password):
            return (
                jsonify(
                    {
                        "error": f"This password is already used by {other['name']}. Choose a unique password for each team."
                    }
                ),
                409,
            )

    pw_hash = generate_password_hash(new_password, method="scrypt")
    db.execute(
        "UPDATE teams SET reg_password_hash = ?, updated_at = ? WHERE id = ?",
        (pw_hash, utc_now_iso(), team_id),
    )
    db.commit()
    return jsonify(
        {
            "ok": True,
            "message": f"Registration password updated for {target['name']}.",
            "teams": get_teams_with_stats(include_drafts=True),
        }
    )


@api_bp.delete("/admin/teams/<int:team_id>")
@admin_api_required
def admin_delete_team(team_id: int):
    db = get_db()
    if not db.execute("SELECT id FROM teams WHERE id = ?", (team_id,)).fetchone():
        return jsonify({"error": "Team not found."}), 404

    cand_count = db.execute(
        "SELECT COUNT(*) FROM candidates WHERE team_id = ?", (team_id,)
    ).fetchone()[0]
    res_count = db.execute(
        "SELECT COUNT(*) FROM results WHERE team_id = ?", (team_id,)
    ).fetchone()[0]
    if cand_count or res_count:
        parts = []
        if cand_count:
            parts.append(f"{cand_count} candidate(s)")
        if res_count:
            parts.append(f"{res_count} result(s)")
        return (
            jsonify(
                {
                    "error": f"Cannot delete this team because it is linked to {' and '.join(parts)}. Remove or reassign them first."
                }
            ),
            409,
        )

    db.execute("DELETE FROM teams WHERE id = ?", (team_id,))
    db.commit()
    return jsonify({"ok": True, "teams": get_teams_with_stats(include_drafts=True)})


# ---------------------------------------------------------------------------
# ADMIN CANDIDATES CRUD
# ---------------------------------------------------------------------------


@api_bp.get("/admin/candidates")
@admin_api_required
def admin_list_candidates():
    search = _clean_text(request.args.get("q"), 120)
    team_id = _parse_int(request.args.get("team_id"))
    category_id = _parse_int(request.args.get("category_id"))
    return jsonify(
        {
            "candidates": get_candidates(
                search=search, team_id=team_id, category_id=category_id
            )
        }
    )


@api_bp.post("/admin/candidates")
@admin_api_required
def admin_create_candidate():
    data = _json_body()
    full_name = _clean_text(data.get("full_name"), 120)
    reg_no = _clean_text(data.get("reg_no"), 40).upper()
    team_id = _parse_int(data.get("team_id"))
    category_id = _parse_int(data.get("category_id"))
    notes = _clean_text(data.get("notes"), 400)

    if not full_name:
        return jsonify({"error": "Candidate name is required."}), 400
    if not reg_no:
        return jsonify({"error": "Registration number is required."}), 400
    if team_id is None:
        return jsonify({"error": "Please select a team for this candidate."}), 400

    db = get_db()
    if not db.execute("SELECT id FROM teams WHERE id = ?", (team_id,)).fetchone():
        return jsonify({"error": "Selected team does not exist."}), 400
    if category_id is not None and not db.execute(
        "SELECT id FROM programme_categories WHERE id = ?", (category_id,)
    ).fetchone():
        return jsonify({"error": "Selected category does not exist."}), 400

    now = utc_now_iso()
    try:
        new_id = insert_returning_id(
            db,
            """
            INSERT INTO candidates (full_name, reg_no, team_id, category_id, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (full_name, reg_no, team_id, category_id, notes, now, now),
        )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        return jsonify({"error": f"Registration number '{reg_no}' is already in use."}), 409

    return jsonify({"ok": True, "id": new_id, "candidates": get_candidates()}), 201


@api_bp.put("/admin/candidates/<int:candidate_id>")
@admin_api_required
def admin_update_candidate(candidate_id: int):
    data = _json_body()
    full_name = _clean_text(data.get("full_name"), 120)
    reg_no = _clean_text(data.get("reg_no"), 40).upper()
    team_id = _parse_int(data.get("team_id"))
    category_id = _parse_int(data.get("category_id"))
    notes = _clean_text(data.get("notes"), 400)

    if not full_name:
        return jsonify({"error": "Candidate name is required."}), 400
    if not reg_no:
        return jsonify({"error": "Registration number is required."}), 400
    if team_id is None:
        return jsonify({"error": "Please select a team for this candidate."}), 400

    db = get_db()
    if not db.execute("SELECT id FROM candidates WHERE id = ?", (candidate_id,)).fetchone():
        return jsonify({"error": "Candidate not found."}), 404
    if not db.execute("SELECT id FROM teams WHERE id = ?", (team_id,)).fetchone():
        return jsonify({"error": "Selected team does not exist."}), 400
    if category_id is not None and not db.execute(
        "SELECT id FROM programme_categories WHERE id = ?", (category_id,)
    ).fetchone():
        return jsonify({"error": "Selected category does not exist."}), 400

    try:
        db.execute(
            """
            UPDATE candidates
            SET full_name = ?, reg_no = ?, team_id = ?, category_id = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (full_name, reg_no, team_id, category_id, notes, utc_now_iso(), candidate_id),
        )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        return jsonify({"error": f"Registration number '{reg_no}' is already in use."}), 409

    return jsonify({"ok": True, "candidates": get_candidates()})


@api_bp.delete("/admin/candidates/<int:candidate_id>")
@admin_api_required
def admin_delete_candidate(candidate_id: int):
    db = get_db()
    if not db.execute("SELECT id FROM candidates WHERE id = ?", (candidate_id,)).fetchone():
        return jsonify({"error": "Candidate not found."}), 404

    res_count = db.execute(
        "SELECT COUNT(*) FROM results WHERE candidate_id = ?", (candidate_id,)
    ).fetchone()[0]
    if res_count:
        return (
            jsonify(
                {
                    "error": f"Cannot delete this candidate because {res_count} result(s) reference them. Delete those results first."
                }
            ),
            409,
        )

    db.execute("DELETE FROM candidates WHERE id = ?", (candidate_id,))
    db.commit()
    return jsonify({"ok": True, "candidates": get_candidates()})


# ---------------------------------------------------------------------------
# ADMIN PROGRAMMES CRUD
# ---------------------------------------------------------------------------

_VALID_PROGRAMME_STATUSES = {"upcoming", "live", "completed"}


def _get_programme_rule(db, programme_id: int) -> dict:
    row = db.execute(
        """
        SELECT
            p.id,
            p.name,
            COALESCE(pc.name, 'Individual') AS category_name,
            COALESCE(pc.entry_type, 'individual') AS entry_type,
            COALESCE(p.max_per_team, pc.max_per_team, 3) AS max_per_team,
            COALESCE(pc.points_1st, 3) AS points_1st,
            COALESCE(pc.points_2nd, 2) AS points_2nd,
            COALESCE(pc.points_3rd, 1) AS points_3rd
        FROM programmes p
        LEFT JOIN programme_categories pc ON pc.id = p.category_id
        WHERE p.id = ?
        """,
        (programme_id,),
    ).fetchone()
    return dict(row) if row else {}


def _sync_programme_participants(db, programme_id: int, raw_ids: Any, now: str) -> Optional[str]:
    if not isinstance(raw_ids, list):
        return None
    clean_ids: list[int] = []
    seen = set()
    for val in raw_ids:
        cid = _parse_int(val)
        if cid is not None and cid not in seen:
            seen.add(cid)
            clean_ids.append(cid)

    valid_rows = []
    if clean_ids:
        ph = ",".join("?" for _ in clean_ids)
        valid_rows = db.execute(
            f"""
            SELECT c.id, c.team_id, t.name AS team_name
            FROM candidates c
            INNER JOIN teams t ON t.id = c.team_id
            WHERE c.id IN ({ph})
            """,
            clean_ids,
        ).fetchall()

    # Enforce per-team participant cap (e.g., max 3 candidates per team for Individual events)
    rule = _get_programme_rule(db, programme_id)
    max_per = int(rule.get("max_per_team") or 0)
    if rule.get("entry_type") == "individual" and max_per > 0:
        counts: dict[str, int] = {}
        for vr in valid_rows:
            tname = vr["team_name"]
            counts[tname] = counts.get(tname, 0) + 1
            if counts[tname] > max_per:
                return f"{rule['category_name']} programmes allow at most {max_per} candidates per team. {tname} has more than {max_per} selected."

    db.execute("DELETE FROM programme_participants WHERE programme_id = ?", (programme_id,))
    if valid_rows:
        db.executemany(
            "INSERT OR IGNORE INTO programme_participants (programme_id, candidate_id, created_at) VALUES (?, ?, ?)",
            [(programme_id, vr["id"], now) for vr in valid_rows],
        )
    return None


def _sync_programme_teams(db, programme_id: int, raw_team_ids: Any, now: str) -> None:
    if not isinstance(raw_team_ids, list):
        return
    clean_ids: list[int] = []
    seen = set()
    for val in raw_team_ids:
        tid = _parse_int(val)
        if tid is not None and tid not in seen:
            seen.add(tid)
            clean_ids.append(tid)
    valid_ids = []
    if clean_ids:
        ph = ",".join("?" for _ in clean_ids)
        valid_ids = [
            r["id"]
            for r in db.execute(f"SELECT id FROM teams WHERE id IN ({ph})", clean_ids).fetchall()
        ]
    db.execute("DELETE FROM programme_teams WHERE programme_id = ?", (programme_id,))
    if valid_ids:
        db.executemany(
            "INSERT OR IGNORE INTO programme_teams (programme_id, team_id, created_at) VALUES (?, ?, ?)",
            [(programme_id, tid, now) for tid in valid_ids],
        )


@api_bp.get("/admin/programmes")
@admin_api_required
def admin_list_programmes():
    return jsonify(
        {
            "programmes": get_programmes_with_stats(),
            "categories": get_categories(),
        }
    )


@api_bp.post("/admin/programmes")
@admin_api_required
def admin_create_programme():
    data = _json_body()
    name = _clean_text(data.get("name"), 120)
    category_id = _parse_int(data.get("category_id"))
    status = _clean_text(data.get("status"), 20).lower() or "upcoming"
    event_date = _clean_text(data.get("event_date"), 20)
    event_time = _clean_text(data.get("event_time"), 20)
    venue = _clean_text(data.get("venue"), 120)
    scheduled_at = _clean_text(data.get("scheduled_at"), 60) or format_schedule(
        event_date, event_time
    )
    description = _clean_text(data.get("description"), 400)
    max_per_team = _parse_int(data.get("max_per_team"))
    if max_per_team is not None and (max_per_team < 1 or max_per_team > 50):
        return jsonify({"error": "Max candidates per team must be between 1 and 50."}), 400

    if not name:
        return jsonify({"error": "Programme name is required."}), 400
    if status not in _VALID_PROGRAMME_STATUSES:
        return jsonify({"error": "Status must be upcoming, live, or completed."}), 400

    db = get_db()
    if category_id is not None and not db.execute(
        "SELECT id FROM programme_categories WHERE id = ?", (category_id,)
    ).fetchone():
        return jsonify({"error": "Selected category does not exist."}), 400

    now = utc_now_iso()
    programme_id = insert_returning_id(
        db,
        """
        INSERT INTO programmes (name, category_id, status, event_date, event_time, venue, scheduled_at, description, max_per_team, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            name,
            category_id,
            status,
            event_date,
            event_time,
            venue,
            scheduled_at,
            description,
            max_per_team,
            now,
            now,
        ),
    )
    if "team_ids" in data:
        _sync_programme_teams(db, programme_id, data.get("team_ids"), now)
    if "participant_ids" in data:
        err = _sync_programme_participants(db, programme_id, data.get("participant_ids"), now)
        if err:
            db.rollback()
            return jsonify({"error": err}), 400
    db.commit()
    return (
        jsonify({"ok": True, "id": programme_id, "programmes": get_programmes_with_stats()}),
        201,
    )


@api_bp.put("/admin/programmes/<int:programme_id>")
@admin_api_required
def admin_update_programme(programme_id: int):
    data = _json_body()
    name = _clean_text(data.get("name"), 120)
    category_id = _parse_int(data.get("category_id"))
    status = _clean_text(data.get("status"), 20).lower() or "upcoming"
    event_date = _clean_text(data.get("event_date"), 20)
    event_time = _clean_text(data.get("event_time"), 20)
    venue = _clean_text(data.get("venue"), 120)
    scheduled_at = _clean_text(data.get("scheduled_at"), 60) or format_schedule(
        event_date, event_time
    )
    description = _clean_text(data.get("description"), 400)

    if not name:
        return jsonify({"error": "Programme name is required."}), 400
    if status not in _VALID_PROGRAMME_STATUSES:
        return jsonify({"error": "Status must be upcoming, live, or completed."}), 400

    db = get_db()
    existing_prog = db.execute("SELECT id, max_per_team FROM programmes WHERE id = ?", (programme_id,)).fetchone()
    if not existing_prog:
        return jsonify({"error": "Programme not found."}), 404
    if category_id is not None and not db.execute(
        "SELECT id FROM programme_categories WHERE id = ?", (category_id,)
    ).fetchone():
        return jsonify({"error": "Selected category does not exist."}), 400

    if "max_per_team" in data:
        max_per_team = _parse_int(data.get("max_per_team"))
        if max_per_team is not None and (max_per_team < 1 or max_per_team > 50):
            return jsonify({"error": "Max candidates per team must be between 1 and 50."}), 400
    else:
        max_per_team = existing_prog["max_per_team"]

    now = utc_now_iso()
    db.execute(
        """
        UPDATE programmes
        SET name = ?, category_id = ?, status = ?, event_date = ?, event_time = ?, venue = ?, scheduled_at = ?, description = ?, max_per_team = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            name,
            category_id,
            status,
            event_date,
            event_time,
            venue,
            scheduled_at,
            description,
            max_per_team,
            now,
            programme_id,
        ),
    )
    if "team_ids" in data:
        _sync_programme_teams(db, programme_id, data.get("team_ids"), now)
    if "participant_ids" in data:
        err = _sync_programme_participants(db, programme_id, data.get("participant_ids"), now)
        if err:
            db.rollback()
            return jsonify({"error": err}), 400
    db.commit()
    return jsonify({"ok": True, "programmes": get_programmes_with_stats()})


@api_bp.get("/admin/programmes/<int:programme_id>/participants")
@admin_api_required
def admin_get_programme_participants(programme_id: int):
    db = get_db()
    if not db.execute("SELECT id FROM programmes WHERE id = ?", (programme_id,)).fetchone():
        return jsonify({"error": "Programme not found."}), 404
    participants = get_programme_participants(programme_id)
    return jsonify(
        {
            "participants": participants,
            "participant_ids": [p["id"] for p in participants],
        }
    )


@api_bp.put("/admin/programmes/<int:programme_id>/participants")
@admin_api_required
def admin_set_programme_participants(programme_id: int):
    db = get_db()
    if not db.execute("SELECT id FROM programmes WHERE id = ?", (programme_id,)).fetchone():
        return jsonify({"error": "Programme not found."}), 404
    data = _json_body()
    candidate_ids = data.get("candidate_ids")
    if not isinstance(candidate_ids, list):
        return jsonify({"error": "candidate_ids list is required."}), 400

    err = _sync_programme_participants(db, programme_id, candidate_ids, utc_now_iso())
    if err:
        db.rollback()
        return jsonify({"error": err}), 400
    db.commit()
    participants = get_programme_participants(programme_id)
    return jsonify(
        {
            "ok": True,
            "participants": participants,
            "participant_ids": [p["id"] for p in participants],
            "programmes": get_programmes_with_stats(),
        }
    )


@api_bp.get("/admin/programmes/<int:programme_id>/teams")
@admin_api_required
def admin_get_programme_teams(programme_id: int):
    db = get_db()
    if not db.execute("SELECT id FROM programmes WHERE id = ?", (programme_id,)).fetchone():
        return jsonify({"error": "Programme not found."}), 404
    teams = get_programme_teams(programme_id)
    return jsonify({"teams": teams, "team_ids": [t["id"] for t in teams]})


@api_bp.put("/admin/programmes/<int:programme_id>/teams")
@admin_api_required
def admin_set_programme_teams(programme_id: int):
    db = get_db()
    if not db.execute("SELECT id FROM programmes WHERE id = ?", (programme_id,)).fetchone():
        return jsonify({"error": "Programme not found."}), 404
    data = _json_body()
    team_ids = data.get("team_ids")
    if not isinstance(team_ids, list):
        return jsonify({"error": "team_ids list is required."}), 400
    _sync_programme_teams(db, programme_id, team_ids, utc_now_iso())
    db.commit()
    teams = get_programme_teams(programme_id)
    return jsonify(
        {
            "ok": True,
            "teams": teams,
            "team_ids": [t["id"] for t in teams],
            "programmes": get_programmes_with_stats(),
        }
    )


@api_bp.post("/admin/programmes/<int:programme_id>/participants")
@admin_api_required
def admin_add_programme_participants(programme_id: int):
    db = get_db()
    if not db.execute("SELECT id FROM programmes WHERE id = ?", (programme_id,)).fetchone():
        return jsonify({"error": "Programme not found."}), 404
    data = _json_body()
    raw_ids = data.get("candidate_ids")
    if raw_ids is None and data.get("candidate_id") is not None:
        raw_ids = [data.get("candidate_id")]
    if not isinstance(raw_ids, list) or not raw_ids:
        return jsonify({"error": "Select at least one candidate to add."}), 400

    # Check team quota before adding (e.g., max 3 candidates per team for Individual events)
    rule = _get_programme_rule(db, programme_id)
    existing_ids = [
        r["candidate_id"]
        for r in db.execute(
            "SELECT candidate_id FROM programme_participants WHERE programme_id = ?",
            (programme_id,),
        ).fetchall()
    ]
    combined = list(dict.fromkeys(existing_ids + [x for x in (_parse_int(v) for v in raw_ids) if x is not None]))
    err = _sync_programme_participants(db, programme_id, combined, utc_now_iso())
    if err:
        db.rollback()
        return jsonify({"error": err}), 400
    added = max(0, len(combined) - len(existing_ids))
    db.commit()
    participants = get_programme_participants(programme_id)
    return jsonify(
        {
            "ok": True,
            "added": added,
            "participants": participants,
            "participant_ids": [p["id"] for p in participants],
            "programmes": get_programmes_with_stats(),
        }
    )


@api_bp.delete("/admin/programmes/<int:programme_id>/participants/<int:candidate_id>")
@admin_api_required
def admin_remove_programme_participant(programme_id: int, candidate_id: int):
    db = get_db()
    db.execute(
        "DELETE FROM programme_participants WHERE programme_id = ? AND candidate_id = ?",
        (programme_id, candidate_id),
    )
    db.commit()
    participants = get_programme_participants(programme_id)
    return jsonify(
        {
            "ok": True,
            "participants": participants,
            "participant_ids": [p["id"] for p in participants],
            "programmes": get_programmes_with_stats(),
        }
    )


@api_bp.delete("/admin/programmes/<int:programme_id>")
@admin_api_required
def admin_delete_programme(programme_id: int):
    db = get_db()
    if not db.execute("SELECT id FROM programmes WHERE id = ?", (programme_id,)).fetchone():
        return jsonify({"error": "Programme not found."}), 404

    res_count = db.execute(
        "SELECT COUNT(*) FROM results WHERE programme_id = ?", (programme_id,)
    ).fetchone()[0]
    if res_count:
        return (
            jsonify(
                {
                    "error": f"Cannot delete this programme because {res_count} result(s) are recorded for it. Delete those results first."
                }
            ),
            409,
        )

    db.execute("DELETE FROM programmes WHERE id = ?", (programme_id,))
    db.commit()
    return jsonify({"ok": True, "programmes": get_programmes_with_stats()})


# ---------------------------------------------------------------------------
# ADMIN RESULTS CRUD & PUBLISH / UNPUBLISH
# ---------------------------------------------------------------------------


@api_bp.get("/admin/results")
@admin_api_required
def admin_list_results():
    programme_id = _parse_int(request.args.get("programme_id"))
    category_id = _parse_int(request.args.get("category_id"))
    team_id = _parse_int(request.args.get("team_id"))
    position = _parse_int(request.args.get("position"))
    search = _clean_text(request.args.get("q"), 120)
    return jsonify(
        {
            "results": get_results(
                published_only=False,
                programme_id=programme_id,
                category_id=category_id,
                team_id=team_id,
                position=position,
                search=search,
            ),
            "groups": get_grouped_results(
                published_only=False,
                programme_id=programme_id,
                category_id=category_id,
                team_id=team_id,
                position=position,
                search=search,
            ),
            "teams": get_teams_with_stats(include_drafts=True),
            "leaderboard_preview": get_leaderboard(include_drafts=True),
            "leaderboard_public": get_leaderboard(include_drafts=False),
            "live_wall": get_live_wall(10),
        }
    )


@api_bp.post("/admin/results/batch")
@admin_api_required
def admin_save_result_batch():
    """Atomically save & optionally publish 1st, 2nd, and 3rd places for one programme as ONE result."""
    data = _json_body()
    programme_id = _parse_int(data.get("programme_id"))
    raw_entries = data.get("entries")
    is_published = 1 if _parse_bool(data.get("is_published")) else 0

    if programme_id is None:
        return jsonify({"error": "Please select a programme."}), 400
    if not isinstance(raw_entries, list) or not raw_entries:
        return jsonify({"error": "Please select at least one winner (1st, 2nd, or 3rd)."}), 400

    db = get_db()
    rule = _get_programme_rule(db, programme_id)
    if not rule:
        return jsonify({"error": "Selected programme does not exist."}), 400

    is_team_event = rule.get("entry_type") == "team"
    clean_entries = []
    seen_cands = set()
    seen_teams = set()

    for idx, entry in enumerate(raw_entries, start=1):
        if not isinstance(entry, dict):
            continue
        position = _parse_int(entry.get("position")) or idx
        if position < 1 or position > 100:
            return jsonify({"error": f"Invalid position '{position}'."}), 400

        candidate_id = _parse_int(entry.get("candidate_id"))
        team_id = _parse_int(entry.get("team_id"))
        points = _parse_float(entry.get("points"))
        note = _clean_text(entry.get("achievement_note"), 160)

        if is_team_event:
            if team_id is None:
                continue  # skip unfilled podium slot
            if not db.execute("SELECT id FROM teams WHERE id = ?", (team_id,)).fetchone():
                return jsonify({"error": f"Selected team for position {position} does not exist."}), 400
            if team_id in seen_teams:
                return jsonify({"error": "Each team can only hold one podium position in the same programme."}), 400
            seen_teams.add(team_id)
            candidate_id = None
        else:
            if candidate_id is None:
                continue  # skip unfilled podium slot
            crow = db.execute(
                "SELECT id, full_name, team_id FROM candidates WHERE id = ?", (candidate_id,)
            ).fetchone()
            if not crow:
                return jsonify({"error": f"Selected candidate for position {position} does not exist."}), 400
            is_reg = db.execute(
                "SELECT 1 FROM programme_participants WHERE programme_id = ? AND candidate_id = ?",
                (programme_id, candidate_id),
            ).fetchone()
            if not is_reg:
                return (
                    jsonify(
                        {
                            "error": f"{crow['full_name']} is not registered for '{rule['name']}'. Register candidates under Manage Programmes → Participants first (max {rule.get('max_per_team', 3)} per team)."
                        }
                    ),
                    400,
                )
            if candidate_id in seen_cands:
                return jsonify({"error": f"{crow['full_name']} cannot be selected for two positions in the same programme."}), 400
            seen_cands.add(candidate_id)
            team_id = crow["team_id"]

        if points is None:
            points = (
                float(rule.get("points_1st") or 0)
                if position == 1
                else float(rule.get("points_2nd") or 0)
                if position == 2
                else float(rule.get("points_3rd") or 0)
                if position == 3
                else 0.0
            )
        if points < 0:
            return jsonify({"error": "Points must be 0 or greater."}), 400

        clean_entries.append((programme_id, candidate_id, team_id, position, points, note))

    if not clean_entries:
        return jsonify({"error": "Please choose at least one winner before saving."}), 400

    now = utc_now_iso()
    published_at = now if is_published else None

    try:
        db.execute("DELETE FROM results WHERE programme_id = ?", (programme_id,))
        db.executemany(
            """
            INSERT INTO results (
                programme_id, candidate_id, team_id, position, points,
                achievement_note, is_published, published_at, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (pid, cid, tid, pos, pts, note, is_published, published_at, now, now)
                for (pid, cid, tid, pos, pts, note) in clean_entries
            ],
        )
        if is_published:
            db.execute(
                "UPDATE programmes SET status = 'completed', updated_at = ? WHERE id = ?",
                (now, programme_id),
            )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        return jsonify({"error": "Duplicate winner entry detected. Please review 1st, 2nd, and 3rd selections."}), 409

    return (
        jsonify(
            {
                "ok": True,
                "saved_count": len(clean_entries),
                "is_published": bool(is_published),
                "results": get_results(published_only=False),
                "groups": get_grouped_results(published_only=False),
                "teams": get_teams_with_stats(include_drafts=True),
                "leaderboard_preview": get_leaderboard(include_drafts=True),
                "leaderboard_public": get_leaderboard(include_drafts=False),
                "live_wall": get_live_wall(10),
                "stats": get_stats(include_drafts=True),
            }
        ),
        201,
    )


@api_bp.patch("/admin/results/programme/<int:programme_id>/publish")
@admin_api_required
def admin_toggle_programme_result_publish(programme_id: int):
    """Publish or unpublish ALL podium entries (1st, 2nd, 3rd) for a programme at once."""
    data = _json_body()
    db = get_db()
    rows = db.execute(
        "SELECT id, is_published FROM results WHERE programme_id = ?", (programme_id,)
    ).fetchall()
    if not rows:
        return jsonify({"error": "No result entries found for this programme."}), 404

    if "is_published" in data:
        target = 1 if _parse_bool(data["is_published"]) else 0
    else:
        any_draft = any(not r["is_published"] for r in rows)
        target = 1 if any_draft else 0

    now = utc_now_iso()
    published_at = now if target else None
    db.execute(
        "UPDATE results SET is_published = ?, published_at = ?, updated_at = ? WHERE programme_id = ?",
        (target, published_at, now, programme_id),
    )
    db.commit()
    return jsonify(
        {
            "ok": True,
            "is_published": bool(target),
            "results": get_results(published_only=False),
            "groups": get_grouped_results(published_only=False),
            "teams": get_teams_with_stats(include_drafts=True),
            "leaderboard_preview": get_leaderboard(include_drafts=True),
            "leaderboard_public": get_leaderboard(include_drafts=False),
            "live_wall": get_live_wall(10),
            "stats": get_stats(include_drafts=True),
        }
    )


@api_bp.delete("/admin/results/programme/<int:programme_id>")
@admin_api_required
def admin_delete_programme_result(programme_id: int):
    """Delete all podium entries for a programme's result at once."""
    db = get_db()
    cur = db.execute("DELETE FROM results WHERE programme_id = ?", (programme_id,))
    if cur.rowcount == 0:
        return jsonify({"error": "No result entries found for this programme."}), 404
    db.commit()
    return jsonify(
        {
            "ok": True,
            "results": get_results(published_only=False),
            "groups": get_grouped_results(published_only=False),
            "teams": get_teams_with_stats(include_drafts=True),
            "leaderboard_preview": get_leaderboard(include_drafts=True),
            "leaderboard_public": get_leaderboard(include_drafts=False),
            "live_wall": get_live_wall(10),
            "stats": get_stats(include_drafts=True),
        }
    )


@api_bp.post("/admin/results")
@admin_api_required
def admin_create_result():
    data = _json_body()
    programme_id = _parse_int(data.get("programme_id"))
    candidate_id = _parse_int(data.get("candidate_id"))
    team_id = _parse_int(data.get("team_id"))
    position = _parse_int(data.get("position"))
    points = _parse_float(data.get("points"))
    achievement_note = _clean_text(data.get("achievement_note"), 160)
    is_published = 1 if _parse_bool(data.get("is_published")) else 0

    if programme_id is None:
        return jsonify({"error": "Please select a programme."}), 400
    if team_id is None:
        return jsonify({"error": "Please select a team."}), 400
    if position is None or position < 1 or position > 100:
        return jsonify({"error": "Position must be a whole number between 1 and 100."}), 400

    db = get_db()
    rule = _get_programme_rule(db, programme_id)
    if not rule:
        return jsonify({"error": "Selected programme does not exist."}), 400

    is_team_event = rule.get("entry_type") == "team"
    if is_team_event:
        candidate_id = None
    else:
        if candidate_id is None:
            return jsonify({"error": "Please select a registered candidate for this Individual programme."}), 400
        if not db.execute("SELECT id FROM candidates WHERE id = ?", (candidate_id,)).fetchone():
            return jsonify({"error": "Selected candidate does not exist."}), 400
        is_registered = db.execute(
            "SELECT 1 FROM programme_participants WHERE programme_id = ? AND candidate_id = ?",
            (programme_id, candidate_id),
        ).fetchone()
        if not is_registered:
            return (
                jsonify(
                    {
                        "error": f"Only candidates registered for '{rule['name']}' can receive a result. Register them under Manage Programmes → Participants first (max {rule.get('max_per_team', 3)} per team)."
                    }
                ),
                400,
            )

    if not db.execute("SELECT id FROM teams WHERE id = ?", (team_id,)).fetchone():
        return jsonify({"error": "Selected team does not exist."}), 400

    # Auto-assign category default points if not explicitly supplied
    if points is None:
        if position == 1:
            points = float(rule.get("points_1st") or 0)
        elif position == 2:
            points = float(rule.get("points_2nd") or 0)
        elif position == 3:
            points = float(rule.get("points_3rd") or 0)
        else:
            points = 0.0
    if points < 0:
        return jsonify({"error": "Points must be 0 or greater."}), 400

    now = utc_now_iso()
    published_at = now if is_published else None
    try:
        new_id = insert_returning_id(
            db,
            """
            INSERT INTO results (
                programme_id, candidate_id, team_id, position, points,
                achievement_note, is_published, published_at, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                programme_id,
                candidate_id,
                team_id,
                position,
                points,
                achievement_note,
                is_published,
                published_at,
                now,
                now,
            ),
        )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        msg = (
            "This team already has a result recorded for the selected programme."
            if is_team_event
            else "This candidate already has a result recorded for the selected programme."
        )
        return jsonify({"error": msg}), 409

    return (
        jsonify(
            {
                "ok": True,
                "id": new_id,
                "results": get_results(published_only=False),
                "live_wall": get_live_wall(10),
            }
        ),
        201,
    )


@api_bp.put("/admin/results/<int:result_id>")
@admin_api_required
def admin_update_result(result_id: int):
    data = _json_body()
    programme_id = _parse_int(data.get("programme_id"))
    candidate_id = _parse_int(data.get("candidate_id"))
    team_id = _parse_int(data.get("team_id"))
    position = _parse_int(data.get("position"))
    points = _parse_float(data.get("points"))
    achievement_note = _clean_text(data.get("achievement_note"), 160)
    is_published = 1 if _parse_bool(data.get("is_published")) else 0

    if programme_id is None or team_id is None:
        return jsonify({"error": "Programme and team are required."}), 400
    if position is None or position < 1 or position > 100:
        return jsonify({"error": "Position must be a whole number between 1 and 100."}), 400

    db = get_db()
    existing = db.execute(
        "SELECT id, is_published, published_at FROM results WHERE id = ?", (result_id,)
    ).fetchone()
    if not existing:
        return jsonify({"error": "Result not found."}), 404

    rule = _get_programme_rule(db, programme_id)
    if not rule:
        return jsonify({"error": "Selected programme does not exist."}), 400

    is_team_event = rule.get("entry_type") == "team"
    if is_team_event:
        candidate_id = None
    else:
        if candidate_id is None:
            return jsonify({"error": "Please select a registered candidate for this Individual programme."}), 400
        if not db.execute("SELECT id FROM candidates WHERE id = ?", (candidate_id,)).fetchone():
            return jsonify({"error": "Selected candidate does not exist."}), 400
        is_registered = db.execute(
            "SELECT 1 FROM programme_participants WHERE programme_id = ? AND candidate_id = ?",
            (programme_id, candidate_id),
        ).fetchone()
        if not is_registered:
            return (
                jsonify(
                    {
                        "error": f"Only candidates registered for '{rule['name']}' can receive a result. Register them under Manage Programmes → Participants first."
                    }
                ),
                400,
            )

    if not db.execute("SELECT id FROM teams WHERE id = ?", (team_id,)).fetchone():
        return jsonify({"error": "Selected team does not exist."}), 400

    if points is None:
        points = (
            float(rule.get("points_1st") or 0)
            if position == 1
            else float(rule.get("points_2nd") or 0)
            if position == 2
            else float(rule.get("points_3rd") or 0)
            if position == 3
            else 0.0
        )
    if points < 0:
        return jsonify({"error": "Points must be 0 or greater."}), 400

    now = utc_now_iso()
    published_at = (existing["published_at"] or now) if is_published else None

    try:
        db.execute(
            """
            UPDATE results
            SET programme_id = ?, candidate_id = ?, team_id = ?, position = ?, points = ?,
                achievement_note = ?, is_published = ?, published_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                programme_id,
                candidate_id,
                team_id,
                position,
                points,
                achievement_note,
                is_published,
                published_at,
                now,
                result_id,
            ),
        )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        msg = (
            "This team already has another result recorded for the selected programme."
            if is_team_event
            else "This candidate already has another result recorded for the selected programme."
        )
        return jsonify({"error": msg}), 409

    return jsonify(
        {
            "ok": True,
            "results": get_results(published_only=False),
            "live_wall": get_live_wall(10),
        }
    )


@api_bp.patch("/admin/results/<int:result_id>/publish")
@admin_api_required
def admin_toggle_result_publish(result_id: int):
    data = _json_body()
    db = get_db()
    existing = db.execute(
        "SELECT id, is_published FROM results WHERE id = ?", (result_id,)
    ).fetchone()
    if not existing:
        return jsonify({"error": "Result not found."}), 404

    if "is_published" in data:
        target = 1 if _parse_bool(data["is_published"]) else 0
    else:
        target = 0 if existing["is_published"] else 1

    now = utc_now_iso()
    published_at = now if target else None
    db.execute(
        "UPDATE results SET is_published = ?, published_at = ?, updated_at = ? WHERE id = ?",
        (target, published_at, now, result_id),
    )
    db.commit()
    return jsonify(
        {
            "ok": True,
            "is_published": bool(target),
            "results": get_results(published_only=False),
            "live_wall": get_live_wall(10),
        }
    )


@api_bp.delete("/admin/results/<int:result_id>")
@admin_api_required
def admin_delete_result(result_id: int):
    db = get_db()
    if not db.execute("SELECT id FROM results WHERE id = ?", (result_id,)).fetchone():
        return jsonify({"error": "Result not found."}), 404

    db.execute("DELETE FROM results WHERE id = ?", (result_id,))
    db.commit()
    return jsonify(
        {
            "ok": True,
            "results": get_results(published_only=False),
            "live_wall": get_live_wall(10),
        }
    )


@api_bp.get("/admin/leaderboard")
@admin_api_required
def admin_leaderboard():
    return jsonify(
        {
            "leaderboard": get_leaderboard(include_drafts=True),
            "leaderboard_public": get_leaderboard(include_drafts=False),
            "teams": get_teams_with_stats(include_drafts=True),
            "top_performers": get_top_performers(12, include_drafts=True),
            "top_performers_public": get_top_performers(12, include_drafts=False),
        }
    )


# ---------------------------------------------------------------------------
# ADMIN GALLERY UPLOAD & MANAGEMENT
# ---------------------------------------------------------------------------


def _allowed_image(filename: str) -> bool:
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    allowed = current_app.config.get(
        "ALLOWED_IMAGE_EXTENSIONS", {"png", "jpg", "jpeg", "webp", "gif"}
    )
    return ext in allowed


@api_bp.get("/admin/gallery")
@admin_api_required
def admin_list_gallery():
    return jsonify({"images": get_gallery_images()})


@api_bp.post("/admin/gallery")
@admin_api_required
def admin_upload_gallery():
    files = request.files.getlist("images") or request.files.getlist("image")
    files = [f for f in files if f and f.filename]
    if not files:
        return jsonify({"error": "Please select at least one image file to upload."}), 400

    caption = _clean_text(request.form.get("caption"), 180)
    upload_dir = Path(current_app.config["GALLERY_UPLOAD_DIR"])
    try:
        upload_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        current_app.logger.exception("Gallery upload dir unavailable: %s", exc)
        return (
            jsonify(
                {
                    "error": "Upload storage directory is not writable in this environment. Configure ESPODIA_GALLERY_DIR or external storage."
                }
            ),
            500,
        )

    db = get_db()
    saved_ids = []
    skipped = []
    now = utc_now_iso()

    for file_obj in files:
        orig_name = secure_filename(file_obj.filename or "") or "photo.jpg"
        if not _allowed_image(orig_name):
            skipped.append(f"{file_obj.filename} (unsupported format)")
            continue
        ext = orig_name.rsplit(".", 1)[1].lower()
        stored_name = f"{uuid.uuid4().hex}.{ext}"
        target_path = upload_dir / stored_name
        try:
            file_obj.save(str(target_path))
        except OSError as exc:
            current_app.logger.exception("Failed to save gallery file %s: %s", stored_name, exc)
            return jsonify({"error": "Failed to write uploaded image to storage."}), 500

        # Basic non-empty check
        if not target_path.exists() or target_path.stat().st_size == 0:
            target_path.unlink(missing_ok=True)
            skipped.append(f"{file_obj.filename} (empty file)")
            continue

        new_id = insert_returning_id(
            db,
            """
            INSERT INTO gallery_images (filename, original_name, caption, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (stored_name, orig_name[:120], caption, now),
        )
        saved_ids.append(new_id)

    db.commit()

    if not saved_ids:
        return (
            jsonify(
                {
                    "error": f"No valid images uploaded. Supported: PNG, JPG, JPEG, WEBP, GIF. Skipped: {', '.join(skipped)}"
                }
            ),
            400,
        )

    return (
        jsonify(
            {
                "ok": True,
                "uploaded_count": len(saved_ids),
                "skipped": skipped,
                "images": get_gallery_images(),
            }
        ),
        201,
    )


@api_bp.put("/admin/gallery/<int:image_id>")
@admin_api_required
def admin_update_gallery_image(image_id: int):
    data = _json_body()
    caption = _clean_text(data.get("caption"), 180)
    db = get_db()
    if not db.execute("SELECT id FROM gallery_images WHERE id = ?", (image_id,)).fetchone():
        return jsonify({"error": "Gallery image not found."}), 404
    db.execute("UPDATE gallery_images SET caption = ? WHERE id = ?", (caption, image_id))
    db.commit()
    return jsonify({"ok": True, "images": get_gallery_images()})


@api_bp.delete("/admin/gallery/<int:image_id>")
@admin_api_required
def admin_delete_gallery_image(image_id: int):
    db = get_db()
    row = db.execute(
        "SELECT id, filename FROM gallery_images WHERE id = ?", (image_id,)
    ).fetchone()
    if not row:
        return jsonify({"error": "Gallery image not found."}), 404

    db.execute("DELETE FROM gallery_images WHERE id = ?", (image_id,))
    db.commit()

    upload_dir = Path(current_app.config["GALLERY_UPLOAD_DIR"])
    safe_name = Path(row["filename"]).name
    file_path = upload_dir / safe_name
    try:
        file_path.unlink(missing_ok=True)
    except OSError:
        pass

    return jsonify({"ok": True, "images": get_gallery_images()})


@api_bp.post("/admin/import-snapshot")
@admin_api_required
def admin_import_snapshot():
    """Idempotently import categories, teams, candidates, programmes, and optional game/entry state."""
    data = _json_body()
    db = get_db()
    now = utc_now_iso()

    counts = {
        "categories": 0,
        "teams": 0,
        "candidates": 0,
        "programmes": 0,
        "programme_participants": 0,
        "programme_teams": 0,
        "captain_slaps": 0,
        "runner_scores": 0,
    }

    try:
        # 1. Categories
        for item in data.get("categories") or []:
            if not isinstance(item, dict):
                continue
            name = _clean_text(item.get("name"), 80)
            if not name:
                continue
            entry_type = _clean_text(item.get("entry_type"), 20).lower()
            if entry_type not in ("individual", "team"):
                entry_type = "individual"
            max_per_team = _parse_int(item.get("max_per_team"))
            if max_per_team is None or max_per_team < 0:
                max_per_team = 1 if entry_type == "team" else 3
            p1 = float(item.get("points_1st") if item.get("points_1st") is not None else 3)
            p2 = float(item.get("points_2nd") if item.get("points_2nd") is not None else 2)
            p3 = float(item.get("points_3rd") if item.get("points_3rd") is not None else 1)
            desc = _clean_text(item.get("description"), 200)

            existing = db.execute(
                "SELECT id FROM programme_categories WHERE LOWER(name) = LOWER(?)", (name,)
            ).fetchone()
            if not existing:
                db.execute(
                    """
                    INSERT INTO programme_categories
                        (name, description, entry_type, max_per_team, points_1st, points_2nd, points_3rd, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (name, desc, entry_type, max_per_team, p1, p2, p3, now),
                )
                counts["categories"] += 1

        cat_map = {
            r["name"].lower(): r["id"]
            for r in db.execute("SELECT id, name FROM programme_categories").fetchall()
        }

        # 2. Teams
        for item in data.get("teams") or []:
            if not isinstance(item, dict):
                continue
            name = _clean_text(item.get("name"), 80)
            if not name:
                continue
            short_code = _clean_text(item.get("short_code"), 10).upper()
            reg_pw_hash = str(item.get("reg_password_hash") or "").strip()[:300]

            existing = db.execute(
                "SELECT id, reg_password_hash FROM teams WHERE LOWER(name) = LOWER(?)", (name,)
            ).fetchone()
            if not existing:
                db.execute(
                    """
                    INSERT INTO teams (name, short_code, reg_password_hash, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (name, short_code, reg_pw_hash, now, now),
                )
                counts["teams"] += 1
            elif reg_pw_hash and not existing["reg_password_hash"]:
                db.execute(
                    "UPDATE teams SET reg_password_hash = ?, updated_at = ? WHERE id = ?",
                    (reg_pw_hash, now, existing["id"]),
                )

        team_map = {
            r["name"].lower(): r["id"]
            for r in db.execute("SELECT id, name FROM teams").fetchall()
        }

        # 3. Candidates
        for item in data.get("candidates") or []:
            if not isinstance(item, dict):
                continue
            full_name = _clean_text(item.get("full_name"), 120)
            reg_no = _clean_text(item.get("reg_no"), 40)
            tname = _clean_text(item.get("team_name"), 80).lower()
            cname = _clean_text(item.get("category_name"), 80).lower()
            notes = _clean_text(item.get("notes"), 240)
            team_id = team_map.get(tname)
            if not full_name or not reg_no or not team_id:
                continue
            cat_id = cat_map.get(cname) if cname else None

            existing = db.execute(
                "SELECT id FROM candidates WHERE LOWER(reg_no) = LOWER(?)", (reg_no,)
            ).fetchone()
            if not existing:
                db.execute(
                    """
                    INSERT INTO candidates (full_name, reg_no, team_id, category_id, notes, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (full_name, reg_no, team_id, cat_id, notes, now, now),
                )
                counts["candidates"] += 1

        cand_map = {
            r["reg_no"].lower(): r["id"]
            for r in db.execute("SELECT id, reg_no FROM candidates").fetchall()
        }

        # 4. Programmes
        for item in data.get("programmes") or []:
            if not isinstance(item, dict):
                continue
            name = _clean_text(item.get("name"), 120)
            if not name:
                continue
            cname = _clean_text(item.get("category_name"), 80).lower()
            cat_id = cat_map.get(cname) if cname else None
            status = _clean_text(item.get("status"), 20).lower()
            if status not in ("upcoming", "live", "completed"):
                status = "upcoming"
            event_date = _clean_text(item.get("event_date"), 20)
            event_time = _clean_text(item.get("event_time"), 20)
            venue = _clean_text(item.get("venue"), 120)
            scheduled_at = _clean_text(item.get("scheduled_at"), 60) or format_schedule(event_date, event_time)
            desc = _clean_text(item.get("description"), 400)

            existing = db.execute(
                "SELECT id FROM programmes WHERE LOWER(name) = LOWER(?)", (name,)
            ).fetchone()
            if not existing:
                db.execute(
                    """
                    INSERT INTO programmes
                        (name, category_id, status, event_date, event_time, venue, scheduled_at, description, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (name, cat_id, status, event_date, event_time, venue, scheduled_at, desc, now, now),
                )
                counts["programmes"] += 1

        prog_map = {
            r["name"].lower(): r["id"]
            for r in db.execute("SELECT id, name FROM programmes").fetchall()
        }

        # 5. Optional programme_participants
        for item in data.get("programme_participants") or []:
            if not isinstance(item, dict):
                continue
            pid = prog_map.get(_clean_text(item.get("programme_name"), 120).lower())
            cid = cand_map.get(_clean_text(item.get("reg_no"), 40).lower())
            if pid and cid:
                db.execute(
                    "INSERT OR IGNORE INTO programme_participants (programme_id, candidate_id, created_at) VALUES (?, ?, ?)",
                    (pid, cid, now),
                )
                counts["programme_participants"] += 1

        # 6. Optional programme_teams
        for item in data.get("programme_teams") or []:
            if not isinstance(item, dict):
                continue
            pid = prog_map.get(_clean_text(item.get("programme_name"), 120).lower())
            tid = team_map.get(_clean_text(item.get("team_name"), 80).lower())
            if pid and tid:
                db.execute(
                    "INSERT OR IGNORE INTO programme_teams (programme_id, team_id, created_at) VALUES (?, ?, ?)",
                    (pid, tid, now),
                )
                counts["programme_teams"] += 1

        # 7. Optional captain_slaps
        for item in data.get("captain_slaps") or []:
            if not isinstance(item, dict):
                continue
            slug = _clean_text(item.get("slug"), 32).lower()
            slap_count = max(0, _parse_int(item.get("slap_count")) or 0)
            if slug:
                db.execute(
                    "UPDATE captain_slaps SET slap_count = ?, updated_at = ? WHERE slug = ? AND slap_count < ?",
                    (slap_count, now, slug, slap_count),
                )
                counts["captain_slaps"] += 1

        # 8. Optional runner_scores
        for item in data.get("runner_scores") or []:
            if not isinstance(item, dict):
                continue
            pname = _clean_text(item.get("player_name"), 36)
            hs = max(0, _parse_int(item.get("high_score")) or 0)
            gp = max(1, _parse_int(item.get("games_played")) or 1)
            if pname:
                existing = db.execute(
                    "SELECT id, high_score FROM runner_scores WHERE LOWER(player_name) = LOWER(?)",
                    (pname,),
                ).fetchone()
                if not existing:
                    db.execute(
                        "INSERT INTO runner_scores (player_name, high_score, games_played, updated_at) VALUES (?, ?, ?, ?)",
                        (pname, hs, gp, now),
                    )
                    counts["runner_scores"] += 1

        db.commit()
    except Exception as exc:
        db.rollback()
        current_app.logger.exception("Snapshot import failed: %s", exc)
        return jsonify({"error": f"Snapshot import failed: {exc}"}), 500

    return jsonify({"ok": True, "imported": counts, "stats": get_stats(include_drafts=True)})
