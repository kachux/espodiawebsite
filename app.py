import os
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, send_from_directory, url_for
from werkzeug.exceptions import NotFound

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
from database import DEFAULT_EVENT_SETTINGS, close_db, get_public_settings, init_db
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

    try:
        init_db(
            Path(app.config["DATABASE_PATH"]),
            str(app.config.get("DATABASE_URL") or ""),
        )
    except Exception as exc:
        app.logger.exception("Database initialization warning on startup: %s", exc)
    app.teardown_appcontext(close_db)
    app.register_blueprint(api_bp)

    @app.context_processor
    def inject_globals():
        try:
            brand = get_public_settings()
        except Exception as exc:
            app.logger.warning("Failed to load public settings: %s", exc)
            brand = dict(DEFAULT_EVENT_SETTINGS)
        return {
            "brand": brand,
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

    @app.get("/sitemap.xml")
    def sitemap_xml():
        return send_from_directory(
            str(Path(app.root_path) / "static"),
            "sitemap.xml",
            mimetype="application/xml",
        )

    @app.get("/media/gallery/<path:filename>")
    def serve_gallery_media(filename: str):
        upload_dir = Path(app.config["GALLERY_UPLOAD_DIR"])
        try:
            upload_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        try:
            return send_from_directory(str(upload_dir), filename)
        except NotFound:
            bundled_dir = Path(app.root_path) / "static" / "uploads" / "gallery"
            if bundled_dir != upload_dir:
                try:
                    return send_from_directory(str(bundled_dir), filename)
                except NotFound:
                    pass
            return jsonify({"error": "Gallery image not found."}), 404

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
    def handle_500(error):
        app.logger.exception("Unhandled 500 error on %s: %s", request.path, error)
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "error": "An internal server error occurred while processing the request.",
                        "code": "INTERNAL_SERVER_ERROR",
                    }
                ),
                500,
            )
        try:
            return render_template("error.html", code=500, message="Internal server error."), 500
        except Exception:
            return (
                "<h1>500 — Internal Server Error</h1><p>Please check server logs or try again.</p>",
                500,
            )

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    host = os.environ.get("HOST", "127.0.0.1")
    app.run(host=host, port=port, debug=False)
