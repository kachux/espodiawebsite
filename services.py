from typing import Any, Optional

from database import get_db


def format_schedule(event_date: str = "", event_time: str = "", scheduled_at: str = "") -> str:
    """Format programme date and time cleanly for display."""
    d = (event_date or "").strip()
    t = (event_time or "").strip()
    parts = []
    if d:
        try:
            from datetime import datetime
            parts.append(datetime.strptime(d, "%Y-%m-%d").strftime("%b %d, %Y"))
        except ValueError:
            parts.append(d)
    if t:
        try:
            from datetime import datetime
            parts.append(datetime.strptime(t, "%H:%M").strftime("%I:%M %p").lstrip("0"))
        except ValueError:
            parts.append(t)
    if parts:
        return " · ".join(parts)
    return (scheduled_at or "").strip()


def _format_points(value: Any) -> int | float:
    num = float(value or 0)
    if num.is_integer():
        return int(num)
    return round(num, 2)


def position_label(pos: int) -> str:
    if pos == 1:
        return "1st"
    if pos == 2:
        return "2nd"
    if pos == 3:
        return "3rd"
    if 11 <= (pos % 100) <= 13:
        return f"{pos}th"
    suffix = {1: "st", 2: "nd", 3: "rd"}.get(pos % 10, "th")
    return f"{pos}{suffix}"


def position_medal(pos: int) -> Optional[str]:
    return {1: "gold", 2: "silver", 3: "bronze"}.get(pos)


def _serialize_result_row(row) -> dict:
    pos = int(row["position"])
    is_team = row["candidate_id"] is None
    return {
        "id": row["id"],
        "programme_id": row["programme_id"],
        "programme_name": row["programme_name"],
        "programme_status": row["programme_status"],
        "category_id": row["category_id"],
        "category_name": row["category_name"] or "Individual",
        "entry_type": row["entry_type"] or ("team" if is_team else "individual"),
        "is_team_entry": is_team,
        "candidate_id": row["candidate_id"],
        "candidate_name": row["team_name"] if is_team else row["candidate_name"],
        "candidate_reg_no": "TEAM" if is_team else (row["candidate_reg_no"] or ""),
        "team_id": row["team_id"],
        "team_name": row["team_name"],
        "team_short_code": row["team_short_code"] or "",
        "position": pos,
        "position_label": position_label(pos),
        "medal": position_medal(pos),
        "points": _format_points(row["points"]),
        "achievement_note": row["achievement_note"] or "",
        "is_published": bool(row["is_published"]),
        "published_at": row["published_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


RESULT_BASE_SELECT = """
    SELECT
        r.id,
        r.programme_id,
        p.name AS programme_name,
        p.status AS programme_status,
        p.category_id AS category_id,
        COALESCE(pc.name, cc.name) AS category_name,
        COALESCE(pc.entry_type, 'individual') AS entry_type,
        r.candidate_id,
        c.full_name AS candidate_name,
        c.reg_no AS candidate_reg_no,
        r.team_id,
        t.name AS team_name,
        t.short_code AS team_short_code,
        r.position,
        r.points,
        r.achievement_note,
        r.is_published,
        r.published_at,
        r.created_at,
        r.updated_at
    FROM results r
    INNER JOIN programmes p ON p.id = r.programme_id
    LEFT JOIN programme_categories pc ON pc.id = p.category_id
    LEFT JOIN candidates c ON c.id = r.candidate_id
    LEFT JOIN programme_categories cc ON cc.id = c.category_id
    INNER JOIN teams t ON t.id = r.team_id
"""


def get_stats(include_drafts: bool = False) -> dict:
    db = get_db()
    candidates = db.execute("SELECT COUNT(*) FROM candidates").fetchone()[0]
    teams = db.execute("SELECT COUNT(*) FROM teams").fetchone()[0]
    programmes = db.execute("SELECT COUNT(*) FROM programmes").fetchone()[0]
    categories = db.execute("SELECT COUNT(*) FROM programme_categories").fetchone()[0]
    # Count each programme's combined podium (1st, 2nd, 3rd) as ONE published result
    published_results = db.execute(
        "SELECT COUNT(DISTINCT programme_id) FROM results WHERE is_published = 1"
    ).fetchone()[0]
    data = {
        "total_candidates": candidates,
        "total_teams": teams,
        "total_programmes": programmes,
        "total_categories": categories,
        "total_published_results": published_results,
    }
    if include_drafts:
        total_results = db.execute(
            "SELECT COUNT(DISTINCT programme_id) FROM results"
        ).fetchone()[0]
        data["total_results"] = total_results
        data["total_draft_results"] = max(0, total_results - published_results)
    return data


def get_live_wall(limit: int = 10) -> list[dict]:
    limit = max(1, min(20, limit))
    rows = get_db().execute(
        f"""
        {RESULT_BASE_SELECT}
        WHERE r.is_published = 1
        ORDER BY COALESCE(r.published_at, r.updated_at) DESC, r.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [_serialize_result_row(r) for r in rows]


def get_results(
    *,
    published_only: bool = True,
    programme_id: Optional[int] = None,
    category_id: Optional[int] = None,
    team_id: Optional[int] = None,
    position: Optional[int] = None,
    search: str = "",
) -> list[dict]:
    clauses = []
    params: list[Any] = []
    if published_only:
        clauses.append("r.is_published = 1")
    if programme_id is not None:
        clauses.append("r.programme_id = ?")
        params.append(programme_id)
    if category_id is not None:
        clauses.append("(p.category_id = ? OR (p.category_id IS NULL AND c.category_id = ?))")
        params.extend([category_id, category_id])
    if team_id is not None:
        clauses.append("r.team_id = ?")
        params.append(team_id)
    if position is not None:
        clauses.append("r.position = ?")
        params.append(position)

    term = search.strip()
    if term:
        like = f"%{term}%"
        clauses.append(
            "(LOWER(p.name) LIKE LOWER(?) OR LOWER(COALESCE(c.full_name, '')) LIKE LOWER(?) OR LOWER(COALESCE(c.reg_no, '')) LIKE LOWER(?) OR LOWER(t.name) LIKE LOWER(?) OR LOWER(COALESCE(pc.name, '')) LIKE LOWER(?))"
        )
        params.extend([like, like, like, like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order_sql = (
        "ORDER BY COALESCE(r.published_at, r.updated_at) DESC, r.programme_id DESC, r.position ASC, r.id DESC"
        if not published_only
        else "ORDER BY p.name ASC, r.position ASC, r.id ASC"
    )
    rows = get_db().execute(f"{RESULT_BASE_SELECT} {where_sql} {order_sql}", params).fetchall()
    return [_serialize_result_row(r) for r in rows]


def get_grouped_results(
    *,
    published_only: bool = True,
    programme_id: Optional[int] = None,
    category_id: Optional[int] = None,
    team_id: Optional[int] = None,
    position: Optional[int] = None,
    search: str = "",
) -> list[dict]:
    items = get_results(
        published_only=published_only,
        programme_id=programme_id,
        category_id=category_id,
        team_id=team_id,
        position=position,
        search=search,
    )
    groups: dict[int, dict] = {}
    db = get_db()
    prog_meta_cache: dict[int, dict] = {}
    for item in items:
        pid = item["programme_id"]
        if pid not in groups:
            if pid not in prog_meta_cache:
                pm = db.execute(
                    "SELECT event_date, event_time, scheduled_at, venue FROM programmes WHERE id = ?",
                    (pid,),
                ).fetchone()
                prog_meta_cache[pid] = {
                    "schedule_display": format_schedule(
                        pm["event_date"] if pm else "",
                        pm["event_time"] if pm else "",
                        pm["scheduled_at"] if pm else "",
                    ),
                    "venue": (pm["venue"] or "") if pm else "",
                }
            meta = prog_meta_cache[pid]
            groups[pid] = {
                "programme_id": pid,
                "programme_name": item["programme_name"],
                "category_id": item["category_id"],
                "category_name": item["category_name"],
                "programme_status": item["programme_status"],
                "schedule_display": meta["schedule_display"],
                "venue": meta["venue"],
                "latest_published_at": item["published_at"] or item["updated_at"],
                "is_published": False,
                "all_published": True,
                "entries": [],
                "entry_type": item["entry_type"],
                "podium": {"1": [], "2": [], "3": [], "4": [], "5": []},
            }
        group = groups[pid]
        group["entries"].append(item)
        if item["is_published"]:
            group["is_published"] = True
        else:
            group["all_published"] = False
        if item["position"] in (1, 2, 3, 4, 5):
            group["podium"][str(item["position"])].append(item)
        ts = item["published_at"] or item["updated_at"] or ""
        if ts > (group["latest_published_at"] or ""):
            group["latest_published_at"] = ts

    grouped_list = list(groups.values())
    for g in grouped_list:
        g["entries"].sort(key=lambda e: (e["position"], e["id"]))
    grouped_list.sort(key=lambda g: g["latest_published_at"] or "", reverse=True)
    return grouped_list


def get_leaderboard(include_drafts: bool = False) -> list[dict]:
    """Compute Championship Table from published results (or include drafts for admin preview)."""
    pub_clause = "" if include_drafts else "AND r.is_published = 1"
    rows = get_db().execute(
        f"""
        SELECT
            t.id AS team_id,
            t.name AS team_name,
            t.short_code AS team_short_code,
            SUM(CASE WHEN r.position = 1 THEN 1 ELSE 0 END) AS gold,
            SUM(CASE WHEN r.position = 2 THEN 1 ELSE 0 END) AS silver,
            SUM(CASE WHEN r.position = 3 THEN 1 ELSE 0 END) AS bronze,
            COALESCE(SUM(r.points), 0) AS total_points,
            COALESCE(SUM(CASE WHEN r.is_published = 1 THEN r.points ELSE 0 END), 0) AS published_points,
            COALESCE(SUM(CASE WHEN r.is_published = 0 THEN r.points ELSE 0 END), 0) AS draft_points,
            COUNT(r.id) AS total_results,
            COUNT(DISTINCT r.candidate_id) AS scoring_candidates
        FROM teams t
        INNER JOIN results r ON r.team_id = t.id {pub_clause}
        GROUP BY t.id, t.name, t.short_code
        ORDER BY total_points DESC, gold DESC, silver DESC, bronze DESC, t.name ASC
        """
    ).fetchall()

    table = []
    for idx, row in enumerate(rows, start=1):
        table.append(
            {
                "rank": idx,
                "team_id": row["team_id"],
                "team_name": row["team_name"],
                "team_short_code": row["team_short_code"] or "",
                "gold": int(row["gold"] or 0),
                "silver": int(row["silver"] or 0),
                "bronze": int(row["bronze"] or 0),
                "total_points": _format_points(row["total_points"]),
                "published_points": _format_points(row["published_points"]),
                "draft_points": _format_points(row["draft_points"]),
                "total_results": int(row["total_results"] or 0),
                "scoring_candidates": int(row["scoring_candidates"] or 0),
            }
        )
    return table


def _achievement_summary(gold: int, silver: int, bronze: int, wins: list[str]) -> str:
    parts = []
    if gold:
        parts.append(f"{gold} Gold")
    if silver:
        parts.append(f"{silver} Silver")
    if bronze:
        parts.append(f"{bronze} Bronze")
    if wins:
        lead = ", ".join(wins[:2])
        if len(wins) > 2:
            lead += f" +{len(wins) - 2} more"
        if parts:
            return f"{' · '.join(parts)} — {lead}"
        return lead
    return " · ".join(parts) if parts else "Published Scorer"


def get_top_performers(limit: int = 12, include_drafts: bool = False) -> list[dict]:
    limit = max(1, min(50, limit))
    db = get_db()
    pub_join = "" if include_drafts else "AND r.is_published = 1"
    pub_where = "" if include_drafts else "r.is_published = 1 AND "
    rows = db.execute(
        f"""
        SELECT
            c.id AS candidate_id,
            c.full_name AS candidate_name,
            c.reg_no AS candidate_reg_no,
            t.id AS team_id,
            t.name AS team_name,
            t.short_code AS team_short_code,
            COALESCE(pc.name, 'Individual') AS category_name,
            SUM(CASE WHEN r.position = 1 THEN 1 ELSE 0 END) AS gold,
            SUM(CASE WHEN r.position = 2 THEN 1 ELSE 0 END) AS silver,
            SUM(CASE WHEN r.position = 3 THEN 1 ELSE 0 END) AS bronze,
            COALESCE(SUM(r.points), 0) AS total_points,
            COUNT(r.id) AS result_count
        FROM candidates c
        INNER JOIN teams t ON t.id = c.team_id
        LEFT JOIN programme_categories pc ON pc.id = c.category_id
        INNER JOIN results r ON r.candidate_id = c.id {pub_join}
        INNER JOIN programmes p ON p.id = r.programme_id
        LEFT JOIN programme_categories ppc ON ppc.id = p.category_id
        WHERE COALESCE(ppc.entry_type, 'individual') = 'individual'
        GROUP BY c.id, c.full_name, c.reg_no, t.id, t.name, t.short_code, pc.name
        HAVING COALESCE(SUM(r.points), 0) > 0
            OR SUM(CASE WHEN r.position = 1 THEN 1 ELSE 0 END) > 0
            OR SUM(CASE WHEN r.position = 2 THEN 1 ELSE 0 END) > 0
            OR SUM(CASE WHEN r.position = 3 THEN 1 ELSE 0 END) > 0
        ORDER BY total_points DESC, gold DESC, silver DESC, bronze DESC, c.full_name ASC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    if not rows:
        return []

    candidate_ids = [r["candidate_id"] for r in rows]
    placeholders = ",".join("?" for _ in candidate_ids)
    win_rows = db.execute(
        f"""
        SELECT r.candidate_id, p.name AS programme_name, r.position, r.achievement_note
        FROM results r
        INNER JOIN programmes p ON p.id = r.programme_id
        LEFT JOIN programme_categories ppc ON ppc.id = p.category_id
        WHERE {pub_where}COALESCE(ppc.entry_type, 'individual') = 'individual'
          AND r.candidate_id IN ({placeholders})
        ORDER BY r.position ASC, r.points DESC
        """,
        candidate_ids,
    ).fetchall()

    achievements_map: dict[int, list[str]] = {cid: [] for cid in candidate_ids}
    for wr in win_rows:
        note = wr["achievement_note"].strip()
        label = f"{wr['programme_name']} ({position_label(int(wr['position']))})"
        achievements_map[wr["candidate_id"]].append(note or label)

    toppers = []
    for idx, row in enumerate(rows, start=1):
        gold = int(row["gold"] or 0)
        silver = int(row["silver"] or 0)
        bronze = int(row["bronze"] or 0)
        toppers.append(
            {
                "rank": idx,
                "candidate_id": row["candidate_id"],
                "candidate_name": row["candidate_name"],
                "candidate_reg_no": row["candidate_reg_no"],
                "team_id": row["team_id"],
                "team_name": row["team_name"],
                "team_short_code": row["team_short_code"] or "",
                "category_name": row["category_name"],
                "gold": gold,
                "silver": silver,
                "bronze": bronze,
                "total_points": _format_points(row["total_points"]),
                "result_count": int(row["result_count"] or 0),
                "achievements": _achievement_summary(
                    gold, silver, bronze, achievements_map[row["candidate_id"]]
                ),
            }
        )
    return toppers


def get_candidates(
    *,
    search: str = "",
    team_id: Optional[int] = None,
    category_id: Optional[int] = None,
) -> list[dict]:
    db = get_db()
    clauses = []
    params: list[Any] = []
    if team_id is not None:
        clauses.append("c.team_id = ?")
        params.append(team_id)
    if category_id is not None:
        clauses.append("c.category_id = ?")
        params.append(category_id)
    term = search.strip()
    if term:
        like = f"%{term}%"
        clauses.append(
            "(LOWER(c.full_name) LIKE LOWER(?) OR LOWER(c.reg_no) LIKE LOWER(?) OR LOWER(t.name) LIKE LOWER(?))"
        )
        params.extend([like, like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = db.execute(
        f"""
        SELECT
            c.id,
            c.full_name,
            c.reg_no,
            c.team_id,
            t.name AS team_name,
            t.short_code AS team_short_code,
            c.category_id,
            COALESCE(pc.name, 'Individual') AS category_name,
            c.notes,
            c.created_at,
            c.updated_at,
            COALESCE(SUM(CASE WHEN r.is_published = 1 AND COALESCE(ppc.entry_type, 'individual') = 'individual' THEN r.points ELSE 0 END), 0) AS total_points,
            SUM(CASE WHEN r.is_published = 1 AND COALESCE(ppc.entry_type, 'individual') = 'individual' AND r.position = 1 THEN 1 ELSE 0 END) AS gold,
            SUM(CASE WHEN r.is_published = 1 AND COALESCE(ppc.entry_type, 'individual') = 'individual' AND r.position = 2 THEN 1 ELSE 0 END) AS silver,
            SUM(CASE WHEN r.is_published = 1 AND COALESCE(ppc.entry_type, 'individual') = 'individual' AND r.position = 3 THEN 1 ELSE 0 END) AS bronze,
            SUM(CASE WHEN r.is_published = 1 AND COALESCE(ppc.entry_type, 'individual') = 'individual' THEN 1 ELSE 0 END) AS published_count
        FROM candidates c
        INNER JOIN teams t ON t.id = c.team_id
        LEFT JOIN programme_categories pc ON pc.id = c.category_id
        LEFT JOIN results r ON r.candidate_id = c.id
        LEFT JOIN programmes rp ON rp.id = r.programme_id
        LEFT JOIN programme_categories ppc ON ppc.id = rp.category_id
        {where_sql}
        GROUP BY c.id, c.full_name, c.reg_no, c.team_id, t.name, t.short_code, c.category_id, pc.name, c.notes, c.created_at, c.updated_at
        ORDER BY c.full_name ASC
        """,
        params,
    ).fetchall()

    if not rows:
        return []

    candidate_ids = [r["id"] for r in rows]
    placeholders = ",".join("?" for _ in candidate_ids)

    # ONLY Individual programme participations appear on personal candidate cards
    part_rows = db.execute(
        f"""
        SELECT
            pp.candidate_id,
            p.id AS programme_id,
            p.name AS programme_name,
            COALESCE(pc.name, 'Individual') AS category_name,
            p.status,
            p.event_date,
            p.event_time,
            p.scheduled_at,
            p.venue
        FROM programme_participants pp
        INNER JOIN programmes p ON p.id = pp.programme_id
        LEFT JOIN programme_categories pc ON pc.id = p.category_id
        WHERE COALESCE(pc.entry_type, 'individual') = 'individual'
          AND pp.candidate_id IN ({placeholders})
        ORDER BY
            CASE WHEN p.event_date = '' THEN 1 ELSE 0 END ASC,
            p.event_date ASC,
            CASE WHEN p.event_time = '' THEN 1 ELSE 0 END ASC,
            p.event_time ASC,
            p.name ASC
        """,
        candidate_ids,
    ).fetchall()

    # ONLY Individual published results appear on personal candidate cards & totals
    prog_rows = db.execute(
        f"""
        SELECT
            r.candidate_id,
            p.id AS programme_id,
            p.name AS programme_name,
            COALESCE(pc.name, 'Individual') AS category_name,
            p.status,
            p.event_date,
            p.event_time,
            p.scheduled_at,
            p.venue,
            r.position,
            r.points,
            r.achievement_note
        FROM results r
        INNER JOIN programmes p ON p.id = r.programme_id
        LEFT JOIN programme_categories pc ON pc.id = p.category_id
        WHERE r.is_published = 1
          AND COALESCE(pc.entry_type, 'individual') = 'individual'
          AND r.candidate_id IN ({placeholders})
        ORDER BY r.position ASC, p.name ASC
        """,
        candidate_ids,
    ).fetchall()

    part_map: dict[int, dict[int, dict]] = {cid: {} for cid in candidate_ids}
    for pt in part_rows:
        cid = pt["candidate_id"]
        pid = pt["programme_id"]
        part_map[cid][pid] = {
            "programme_id": pid,
            "programme_name": pt["programme_name"],
            "category_name": pt["category_name"],
            "status": pt["status"],
            "event_date": pt["event_date"] or "",
            "event_time": pt["event_time"] or "",
            "schedule_display": format_schedule(pt["event_date"], pt["event_time"], pt["scheduled_at"]),
            "venue": pt["venue"] or "",
            "has_result": False,
            "position": None,
            "position_label": None,
            "points": None,
            "achievement_note": "",
        }

    ach_map: dict[int, list[str]] = {cid: [] for cid in candidate_ids}
    for pr in prog_rows:
        cid = pr["candidate_id"]
        pid = pr["programme_id"]
        pos = int(pr["position"])
        if pid not in part_map[cid]:
            part_map[cid][pid] = {
                "programme_id": pid,
                "programme_name": pr["programme_name"],
                "category_name": pr["category_name"],
                "status": pr["status"],
                "event_date": pr["event_date"] or "",
                "event_time": pr["event_time"] or "",
                "schedule_display": format_schedule(pr["event_date"], pr["event_time"], pr["scheduled_at"]),
                "venue": pr["venue"] or "",
            }
        part_map[cid][pid].update(
            {
                "has_result": True,
                "position": pos,
                "position_label": position_label(pos),
                "points": _format_points(pr["points"]),
                "achievement_note": pr["achievement_note"].strip(),
            }
        )
        if pr["achievement_note"].strip():
            ach_map[cid].append(pr["achievement_note"].strip())
        elif pos in (1, 2, 3, 4, 5):
            ach_map[cid].append(f"{position_label(pos)} in {pr['programme_name']}")

    result = []
    for r in rows:
        cid = r["id"]
        participations = list(part_map[cid].values())
        result.append(
            {
                "id": cid,
                "full_name": r["full_name"],
                "reg_no": r["reg_no"],
                "team_id": r["team_id"],
                "team_name": r["team_name"],
                "team_short_code": r["team_short_code"] or "",
                "category_id": r["category_id"],
                "category_name": r["category_name"],
                "notes": r["notes"] or "",
                "total_points": _format_points(r["total_points"]),
                "gold": int(r["gold"] or 0),
                "silver": int(r["silver"] or 0),
                "bronze": int(r["bronze"] or 0),
                "published_count": int(r["published_count"] or 0),
                "programmes": [p["programme_name"] for p in participations],
                "participations": participations,
                "achievements": ach_map[cid],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
        )
    return result


def get_candidate_detail(candidate_id: int) -> Optional[dict]:
    db = get_db()
    row = db.execute(
        """
        SELECT
            c.id,
            c.full_name,
            c.reg_no,
            c.team_id,
            t.name AS team_name,
            t.short_code AS team_short_code,
            c.category_id,
            COALESCE(pc.name, 'General') AS category_name,
            c.notes,
            c.created_at,
            c.updated_at
        FROM candidates c
        INNER JOIN teams t ON t.id = c.team_id
        LEFT JOIN programme_categories pc ON pc.id = c.category_id
        WHERE c.id = ?
        """,
        (candidate_id,),
    ).fetchone()
    if not row:
        return None

    res_rows = db.execute(
        f"""
        {RESULT_BASE_SELECT}
        WHERE r.candidate_id = ?
          AND r.is_published = 1
          AND COALESCE(pc.entry_type, 'individual') = 'individual'
        ORDER BY r.position ASC, COALESCE(r.published_at, r.updated_at) DESC
        """,
        (candidate_id,),
    ).fetchall()
    results = [_serialize_result_row(rr) for rr in res_rows]
    res_by_prog = {item["programme_id"]: item for item in results}

    part_rows = db.execute(
        """
        SELECT
            p.id AS programme_id,
            p.name AS programme_name,
            COALESCE(pc.name, 'Individual') AS category_name,
            p.status,
            p.event_date,
            p.event_time,
            p.scheduled_at,
            p.venue
        FROM programme_participants pp
        INNER JOIN programmes p ON p.id = pp.programme_id
        LEFT JOIN programme_categories pc ON pc.id = p.category_id
        WHERE pp.candidate_id = ?
          AND COALESCE(pc.entry_type, 'individual') = 'individual'
        ORDER BY
            CASE WHEN p.event_date = '' THEN 1 ELSE 0 END ASC,
            p.event_date ASC,
            CASE WHEN p.event_time = '' THEN 1 ELSE 0 END ASC,
            p.event_time ASC,
            p.name ASC
        """,
        (candidate_id,),
    ).fetchall()

    participations = []
    seen_pids = set()
    for pt in part_rows:
        pid = pt["programme_id"]
        seen_pids.add(pid)
        linked = res_by_prog.get(pid)
        participations.append(
            {
                "programme_id": pid,
                "programme_name": pt["programme_name"],
                "category_name": pt["category_name"],
                "status": pt["status"],
                "event_date": pt["event_date"] or "",
                "event_time": pt["event_time"] or "",
                "schedule_display": format_schedule(
                    pt["event_date"], pt["event_time"], pt["scheduled_at"]
                ),
                "venue": pt["venue"] or "",
                "has_result": bool(linked),
                "position": linked["position"] if linked else None,
                "position_label": linked["position_label"] if linked else None,
                "points": linked["points"] if linked else None,
                "achievement_note": linked["achievement_note"] if linked else "",
            }
        )
    # Include any programme where a published result exists without pre-registration
    for item in results:
        pid = item["programme_id"]
        if pid not in seen_pids:
            pmeta = db.execute(
                "SELECT event_date, event_time, scheduled_at, venue, status FROM programmes WHERE id = ?",
                (pid,),
            ).fetchone()
            participations.append(
                {
                    "programme_id": pid,
                    "programme_name": item["programme_name"],
                    "category_name": item["category_name"],
                    "status": pmeta["status"] if pmeta else "completed",
                    "event_date": (pmeta["event_date"] or "") if pmeta else "",
                    "event_time": (pmeta["event_time"] or "") if pmeta else "",
                    "schedule_display": format_schedule(
                        pmeta["event_date"] if pmeta else "",
                        pmeta["event_time"] if pmeta else "",
                        pmeta["scheduled_at"] if pmeta else "",
                    ),
                    "venue": (pmeta["venue"] or "") if pmeta else "",
                    "has_result": True,
                    "position": item["position"],
                    "position_label": item["position_label"],
                    "points": item["points"],
                    "achievement_note": item["achievement_note"],
                }
            )

    gold = sum(1 for item in results if item["position"] == 1)
    silver = sum(1 for item in results if item["position"] == 2)
    bronze = sum(1 for item in results if item["position"] == 3)
    total_points = _format_points(sum(float(item["points"]) for item in results))

    return {
        "id": row["id"],
        "full_name": row["full_name"],
        "reg_no": row["reg_no"],
        "team_id": row["team_id"],
        "team_name": row["team_name"],
        "team_short_code": row["team_short_code"] or "",
        "category_id": row["category_id"],
        "category_name": row["category_name"],
        "notes": row["notes"] or "",
        "gold": gold,
        "silver": silver,
        "bronze": bronze,
        "total_points": total_points,
        "results": results,
        "participations": participations,
        "programmes": [item["programme_name"] for item in participations],
        "achievements": [
            item["achievement_note"]
            if item["achievement_note"]
            else f"{item['position_label']} Place — {item['programme_name']}"
            for item in results
            if item["achievement_note"] or item["position"] in (1, 2, 3)
        ],
        "created_at": row["created_at"],
    }


def get_teams_with_stats(include_drafts: bool = False) -> list[dict]:
    cond = "1=1" if include_drafts else "r.is_published = 1"
    rows = get_db().execute(
        f"""
        SELECT
            t.id,
            t.name,
            t.short_code,
            CASE WHEN t.reg_password_hash != '' THEN 1 ELSE 0 END AS has_reg_password,
            t.created_at,
            t.updated_at,
            (SELECT COUNT(*) FROM candidates c WHERE c.team_id = t.id) AS member_count,
            COALESCE(SUM(CASE WHEN {cond} AND r.position = 1 THEN 1 ELSE 0 END), 0) AS gold,
            COALESCE(SUM(CASE WHEN {cond} AND r.position = 2 THEN 1 ELSE 0 END), 0) AS silver,
            COALESCE(SUM(CASE WHEN {cond} AND r.position = 3 THEN 1 ELSE 0 END), 0) AS bronze,
            COALESCE(SUM(CASE WHEN {cond} THEN r.points ELSE 0 END), 0) AS total_points,
            COALESCE(SUM(CASE WHEN r.is_published = 1 THEN r.points ELSE 0 END), 0) AS published_points,
            COALESCE(SUM(CASE WHEN r.is_published = 0 THEN r.points ELSE 0 END), 0) AS draft_points,
            SUM(CASE WHEN r.is_published = 1 THEN 1 ELSE 0 END) AS published_results
        FROM teams t
        LEFT JOIN results r ON r.team_id = t.id
        GROUP BY t.id, t.name, t.short_code, t.created_at, t.updated_at
        ORDER BY total_points DESC, gold DESC, silver DESC, bronze DESC, t.name ASC
        """
    ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "short_code": r["short_code"] or "",
            "has_reg_password": bool(r["has_reg_password"]),
            "member_count": int(r["member_count"] or 0),
            "gold": int(r["gold"] or 0),
            "silver": int(r["silver"] or 0),
            "bronze": int(r["bronze"] or 0),
            "total_points": _format_points(r["total_points"]),
            "published_points": _format_points(r["published_points"]),
            "draft_points": _format_points(r["draft_points"]),
            "published_results": int(r["published_results"] or 0),
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]


def get_programme_participants(programme_id: int) -> list[dict]:
    rows = get_db().execute(
        """
        SELECT
            c.id,
            c.full_name,
            c.reg_no,
            c.team_id,
            t.name AS team_name,
            t.short_code AS team_short_code,
            c.category_id,
            COALESCE(pc.name, 'General') AS category_name,
            c.notes,
            pp.created_at AS assigned_at
        FROM programme_participants pp
        INNER JOIN candidates c ON c.id = pp.candidate_id
        INNER JOIN teams t ON t.id = c.team_id
        LEFT JOIN programme_categories pc ON pc.id = c.category_id
        WHERE pp.programme_id = ?
        ORDER BY t.name ASC, c.reg_no ASC, c.full_name ASC
        """,
        (programme_id,),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "full_name": r["full_name"],
            "reg_no": r["reg_no"],
            "team_id": r["team_id"],
            "team_name": r["team_name"],
            "team_short_code": r["team_short_code"] or "",
            "category_id": r["category_id"],
            "category_name": r["category_name"],
            "notes": r["notes"] or "",
            "assigned_at": r["assigned_at"],
        }
        for r in rows
    ]


def get_programme_teams(programme_id: int) -> list[dict]:
    rows = get_db().execute(
        """
        SELECT t.id, t.name, t.short_code, pt.created_at AS assigned_at
        FROM programme_teams pt
        INNER JOIN teams t ON t.id = pt.team_id
        WHERE pt.programme_id = ?
        ORDER BY t.name ASC
        """,
        (programme_id,),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "short_code": r["short_code"] or "",
            "assigned_at": r["assigned_at"],
        }
        for r in rows
    ]


def get_programmes_with_stats() -> list[dict]:
    db = get_db()
    rows = db.execute(
        """
        SELECT
            p.id,
            p.name,
            p.category_id,
            COALESCE(pc.name, 'Individual') AS category_name,
            COALESCE(pc.entry_type, 'individual') AS entry_type,
            COALESCE(p.max_per_team, pc.max_per_team, 3) AS max_per_team,
            p.max_per_team AS max_per_team_override,
            COALESCE(pc.points_1st, 3) AS points_1st,
            COALESCE(pc.points_2nd, 2) AS points_2nd,
            COALESCE(pc.points_3rd, 1) AS points_3rd,
            p.status,
            p.event_date,
            p.event_time,
            p.venue,
            p.scheduled_at,
            p.description,
            p.created_at,
            p.updated_at,
            (SELECT COUNT(*) FROM programme_participants pp WHERE pp.programme_id = p.id) AS cand_count,
            (SELECT COUNT(*) FROM programme_teams pt WHERE pt.programme_id = p.id) AS team_count,
            COUNT(r.id) AS result_count,
            SUM(CASE WHEN r.is_published = 1 THEN 1 ELSE 0 END) AS published_count
        FROM programmes p
        LEFT JOIN programme_categories pc ON pc.id = p.category_id
        LEFT JOIN results r ON r.programme_id = p.id
        GROUP BY p.id, p.name, p.category_id, pc.name, pc.entry_type, p.max_per_team, pc.max_per_team, pc.points_1st, pc.points_2nd, pc.points_3rd, p.status, p.event_date, p.event_time, p.venue, p.scheduled_at, p.description, p.created_at, p.updated_at
        ORDER BY
            CASE COALESCE(pc.name, 'Individual')
                WHEN 'Individual' THEN 1
                WHEN 'Group' THEN 2
                WHEN 'General' THEN 3
                ELSE 4
            END ASC,
            p.id ASC
        """
    ).fetchall()

    participant_ids_map: dict[int, list[int]] = {r["id"]: [] for r in rows}
    team_ids_map: dict[int, list[int]] = {r["id"]: [] for r in rows}
    if rows:
        pids = [r["id"] for r in rows]
        ph = ",".join("?" for _ in pids)
        pp_rows = db.execute(
            f"SELECT programme_id, candidate_id FROM programme_participants WHERE programme_id IN ({ph})",
            pids,
        ).fetchall()
        for pr in pp_rows:
            participant_ids_map[pr["programme_id"]].append(pr["candidate_id"])

        pt_rows = db.execute(
            f"SELECT programme_id, team_id FROM programme_teams WHERE programme_id IN ({ph})",
            pids,
        ).fetchall()
        for ptr in pt_rows:
            team_ids_map[ptr["programme_id"]].append(ptr["team_id"])

    result_list = []
    for r in rows:
        is_marathon = (r["name"] or "").strip().lower() == "marathon"
        p1 = 5 if is_marathon else _format_points(r["points_1st"])
        p2 = 4 if is_marathon else _format_points(r["points_2nd"])
        p3 = 3 if is_marathon else _format_points(r["points_3rd"])
        result_list.append(
            {
                "id": r["id"],
                "name": r["name"],
                "category_id": r["category_id"],
                "category_name": r["category_name"],
                "entry_type": r["entry_type"],
                "max_per_team": int(r["max_per_team"] or 0),
                "max_per_team_override": int(r["max_per_team_override"]) if r["max_per_team_override"] is not None else None,
                "max_positions": 5 if is_marathon else 3,
                "points_1st": p1,
                "points_2nd": p2,
                "points_3rd": p3,
                "points_4th": 2 if is_marathon else 0,
                "points_5th": 1 if is_marathon else 0,
                "status": r["status"],
                "event_date": r["event_date"] or "",
                "event_time": r["event_time"] or "",
                "venue": r["venue"] or "",
                "scheduled_at": r["scheduled_at"] or "",
                "schedule_display": format_schedule(r["event_date"], r["event_time"], r["scheduled_at"]),
                "description": r["description"] or "",
                "participant_count": int(r["team_count"] or 0) if r["entry_type"] == "team" else int(r["cand_count"] or 0),
                "participant_ids": participant_ids_map.get(r["id"], []),
                "team_ids": team_ids_map.get(r["id"], []),
                "result_count": int(r["result_count"] or 0),
                "published_count": int(r["published_count"] or 0),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
        )
    return result_list


def get_categories() -> list[dict]:
    rows = get_db().execute(
        """
        SELECT
            pc.id,
            pc.name,
            pc.description,
            pc.entry_type,
            pc.max_per_team,
            pc.points_1st,
            pc.points_2nd,
            pc.points_3rd,
            pc.created_at,
            (SELECT COUNT(*) FROM programmes p WHERE p.category_id = pc.id) AS programme_count,
            (SELECT COUNT(*) FROM candidates c WHERE c.category_id = pc.id) AS candidate_count
        FROM programme_categories pc
        ORDER BY
            CASE pc.name
                WHEN 'Individual' THEN 1
                WHEN 'Group' THEN 2
                WHEN 'General' THEN 3
                ELSE 4
            END ASC,
            pc.name ASC
        """
    ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "description": r["description"] or "",
            "entry_type": r["entry_type"] or "individual",
            "max_per_team": int(r["max_per_team"] or 0),
            "points_1st": _format_points(r["points_1st"]),
            "points_2nd": _format_points(r["points_2nd"]),
            "points_3rd": _format_points(r["points_3rd"]),
            "programme_count": int(r["programme_count"] or 0),
            "candidate_count": int(r["candidate_count"] or 0),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def get_gallery_images(limit: Optional[int] = None) -> list[dict]:
    sql = """
        SELECT id, filename, original_name, caption, created_at
        FROM gallery_images
        ORDER BY created_at DESC, id DESC
    """
    params: list[Any] = []
    if limit is not None:
        sql += " LIMIT ?"
        params.append(max(1, min(100, int(limit))))
    rows = get_db().execute(sql, params).fetchall()
    return [
        {
            "id": r["id"],
            "filename": r["filename"],
            "url": f"/media/gallery/{r['filename']}",
            "original_name": r["original_name"] or "",
            "caption": r["caption"] or "",
            "created_at": r["created_at"],
        }
        for r in rows
    ]
