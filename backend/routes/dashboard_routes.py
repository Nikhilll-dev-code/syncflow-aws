"""Health and dashboard summary API routes."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/api/health")
def health_check():
    config = current_app.extensions["syncflow_config"]
    return jsonify({"status": "ok", "mode": config.mode})


@dashboard_bp.get("/api/dashboard/summary")
def dashboard_summary():
    config = current_app.extensions["syncflow_config"]
    reporting = current_app.extensions["reporting_service"]
    return jsonify(reporting.get_dashboard_summary(mode=config.mode))
