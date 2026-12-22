"""Frontend static page and asset serving routes."""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, send_from_directory

FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"

frontend_bp = Blueprint("frontend", __name__)


@frontend_bp.get("/")
def serve_dashboard():
    return send_from_directory(FRONTEND_DIR, "index.html")


@frontend_bp.get("/upload")
@frontend_bp.get("/upload.html")
def serve_upload():
    return send_from_directory(FRONTEND_DIR, "upload.html")


@frontend_bp.get("/records")
@frontend_bp.get("/records.html")
def serve_records():
    return send_from_directory(FRONTEND_DIR, "records.html")


@frontend_bp.get("/history")
@frontend_bp.get("/history.html")
def serve_history():
    return send_from_directory(FRONTEND_DIR, "history.html")


@frontend_bp.get("/job")
@frontend_bp.get("/job-detail.html")
def serve_job_detail():
    return send_from_directory(FRONTEND_DIR, "job-detail.html")


@frontend_bp.get("/errors")
@frontend_bp.get("/errors.html")
def serve_errors():
    return send_from_directory(FRONTEND_DIR, "errors.html")


@frontend_bp.get("/about")
@frontend_bp.get("/about.html")
def serve_about():
    return send_from_directory(FRONTEND_DIR, "about.html")


@frontend_bp.get("/css/<path:filename>")
def serve_css(filename: str):
    return send_from_directory(FRONTEND_DIR / "css", filename)


@frontend_bp.get("/js/<path:filename>")
def serve_js(filename: str):
    return send_from_directory(FRONTEND_DIR / "js", filename)
