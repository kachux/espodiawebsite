# ESPODIA 2K26 — Official Sports Meet Portal

A complete, responsive, full-stack sports championship portal built for **ESPODIA 2K26**.

## Features

- **Public Portal (No public login or sign-up)**
  - **Home / Hero**: Full-screen championship landing page with oversized Poppins typography, abstract athletic track graphics, live KPI counters, Live Results Wall preview, Championship Table, and Espodia Top Performers.
  - **Live Results Wall (`/live-wall`)**: Displays the latest 10 published results (newest first) with automatic background polling.
  - **Results (`/results`)**: Programme-grouped result cards with podium styling and filters for Programme, Category, Team, Position, and search.
  - **Candidates (`/candidates`)**: Independent athlete directory with real-time search (name, registration number, team), team/category filters, and clickable detailed profile modal.
  - **Leaderboard (`/leaderboard`)**: Official Championship Table calculated automatically from published results (tie-break: Points → Gold → Silver → Bronze) plus Espodia Top Performers.
- **Secure Admin Dashboard (`/admin/login` → `/admin`)**
  - Password-only authentication (no username/email) backed by salted `scrypt` password hashing, CSRF protection, rate limiting, and session versioning.
  - Full CRUD for **Teams**, **Programme Categories**, **Candidates** (unique registration numbers), **Programmes**, **Results**, **Live Wall** publishing/unpublishing, **Event Branding Settings**, and **Change Password**.
  - Changing the password immediately invalidates the previous password and signs out other active sessions.
- **Blank Initial Database**: Starts completely empty with polished empty states across every public and admin view.

## Tech Stack

- **Backend**: Python 3.13 + Flask 3.1 + Werkzeug
- **Database**: SQLite (WAL mode, foreign keys enabled) stored persistently at `instance/espodia.db`. An equivalent Supabase/PostgreSQL schema is included at `database/schema_postgres.sql`.
- **Frontend**: Server-rendered Jinja2 templates, custom CSS design system (`#080808`, `#121212`, `#191919`, `#C6FF00`, `#FFFFFF`, `#A1A1A1`, `#292929`), Poppins typography, vanilla JavaScript.

## Running Locally

```bash
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000` in your browser. Access the admin console from the subtle **Admin** link in the footer (or `/admin/login`).

> **Admin Access**: Use your configured initial password (`ESPODIA_INITIAL_ADMIN_PASSWORD` env var on first boot, or the seeded initial password from your deployment spec) and update it immediately inside **Admin → Change Password**.

## Environment Variables (Optional)

| Variable | Description |
| --- | --- |
| `ESPODIA_SECRET_KEY` | Custom secret key for signed admin session cookies (auto-generated and persisted at `instance/.secret_key` if omitted). |
| `ESPODIA_DB_PATH` | Override path to SQLite database file. |
| `ESPODIA_INITIAL_ADMIN_PASSWORD` | Set a custom initial password before first database initialization. |
| `ESPODIA_COOKIE_SECURE` | Set to `1` in production over HTTPS to enforce `Secure` session cookies. |
| `HOST` / `PORT` | Server bind host/port (defaults to `127.0.0.1:5000`). |
