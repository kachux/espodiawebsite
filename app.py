import os
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, send_from_directory, url_for

from api import api_bp
from auth import (
    admin_page_required,
    get_authenticated_team,
    get_or_create_csrf_token,
    get_or_create_team_csrf,
    is_admin_authenticated,
    team_page_required,
)
from config import Config
from database import close_db, get_public_settings, init_db
from services import (
    get_gallery_images,
    get_grouped_results,
    get_leaderboard,
    get_live_wall,
    get_stats,
    get_top_performers,
)


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    init_db(Path(app.config["DATABASE_PATH"]))
    app.teardown_appcontext(close_db)
    app.register_blueprint(api_bp)

    @app.context_processor
    def inject_globals():
        return {
            "brand": get_public_settings(),
            "current_path": request.path,
        }

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/admin") or request.path.startswith("/api/admin") or request.path.startswith("/register") or request.path.startswith("/api/team"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return response

    # ------------------------------------------------------------------
    # PUBLIC PAGES (no login, no registration)
    # ------------------------------------------------------------------

    @app.get("/")
    def home_page():
        return render_template(
            "index.html",
            page_id="home",
            stats=get_stats(include_drafts=False),
            live_wall=get_live_wall(10),
            result_groups=get_grouped_results(published_only=True)[:10],
            leaderboard=get_leaderboard(),
            top_performers=get_top_performers(6),
        )

    @app.get("/results")
    def results_page():
        return render_template(
            "results.html",
            page_id="results",
            stats=get_stats(include_drafts=False),
        )

    @app.get("/candidates")
    def candidates_page():
        return render_template(
            "candidates.html",
            page_id="candidates",
            stats=get_stats(include_drafts=False),
        )

    @app.get("/leaderboard")
    def leaderboard_page():
        return render_template(
            "leaderboard.html",
            page_id="leaderboard",
            stats=get_stats(include_drafts=False),
            leaderboard=get_leaderboard(),
            top_performers=get_top_performers(12),
        )

    @app.get("/media/gallery/<path:filename>")
    def serve_gallery_media(filename: str):
        upload_dir = Path(app.config["GALLERY_UPLOAD_DIR"])
        upload_dir.mkdir(parents=True, exist_ok=True)
        return send_from_directory(str(upload_dir), filename)

    @app.get("/game")
    def runner_game_page():
        return render_template(
            "runner_game.html",
            page_id="game",
            stats=get_stats(include_drafts=False),
        )

    @app.get("/gallery")
    def gallery_page():
        images = get_gallery_images()
        return render_template(
            "gallery.html",
            page_id="gallery",
            images=images,
            stats=get_stats(include_drafts=False),
        )

    @app.get("/live-wall")
    def live_wall_page():
        return render_template(
            "live_wall.html",
            page_id="live-wall",
            stats=get_stats(include_drafts=False),
            live_wall=get_live_wall(10),
            result_groups=get_grouped_results()[:10],
            gallery=get_gallery_images(5),
            leaderboard=get_leaderboard(),
            top_performers=get_top_performers(10),
        )

    # ------------------------------------------------------------------
    # TEAM CAPTAIN REGISTRATION PORTAL (password-only per team)
    # ------------------------------------------------------------------

    @app.get("/register")
    def team_login_page():
        if get_authenticated_team():
            return redirect(url_for("team_register_portal_page"))
        return render_template("team_login.html")

    @app.get("/register/portal")
    @team_page_required
    def team_register_portal_page():
        return render_template(
            "team_register.html",
            team=get_authenticated_team(),
            team_csrf_token=get_or_create_team_csrf(),
        )

    # ------------------------------------------------------------------
    # ADMIN PAGES (password-only authentication)
    # ------------------------------------------------------------------

    @app.get("/admin/login")
    def admin_login_page():
        if is_admin_authenticated():
            return redirect(url_for("admin_dashboard_page"))
        return render_template("admin_login.html")

    @app.get("/admin")
    @admin_page_required
    def admin_dashboard_page():
        return render_template(
            "admin_dashboard.html",
            csrf_token=get_or_create_csrf_token(),
        )

    # ------------------------------------------------------------------
    # ERROR HANDLERS
    # ------------------------------------------------------------------

    @app.errorhandler(404)
    def handle_404(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Endpoint not found."}), 404
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(500)
    def handle_500(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "An internal server error occurred."}), 500
        return render_template("error.html", code=500, message="Internal server error."), 500

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    host = os.environ.get("HOST", "127.0.0.1")
    app.run(host=host, port=port, debug=False)
