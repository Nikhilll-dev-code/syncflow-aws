"""Shared Flask application assembly used by both app.py (Local) and app_aws.py (EC2)."""

from __future__ import annotations

import logging

from flask import Flask, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from backend.adapters.interfaces import (
    CustomerRepository,
    FileStorage,
    JobDispatcher,
    JobRepository,
)
from backend.config import AppConfig
from backend.routes import error_response
from backend.routes.dashboard_routes import dashboard_bp
from backend.routes.frontend_routes import frontend_bp
from backend.routes.job_routes import job_bp
from backend.routes.record_routes import record_bp
from backend.routes.sync_routes import sync_bp
from backend.routes.upload_routes import upload_bp
from backend.services.reporting_service import ReportingService
from backend.services.sync_engine import SyncEngine


def build_flask_app(
    *,
    config: AppConfig,
    logger: logging.Logger,
    file_storage: FileStorage,
    customer_repo: CustomerRepository,
    job_repo: JobRepository,
    sync_engine: SyncEngine,
    job_dispatcher: JobDispatcher,
    reporting_service: ReportingService,
) -> Flask:
    """Wire shared blueprints, extensions, and error handlers onto a Flask instance."""
    app = Flask(__name__, static_folder=None)
    app.config["SECRET_KEY"] = config.secret_key
    app.config["MAX_CONTENT_LENGTH"] = config.max_content_length
    app.config["TESTING"] = config.testing

    app.extensions["syncflow_config"] = config
    app.extensions["syncflow_logger"] = logger
    app.extensions["file_storage"] = file_storage
    app.extensions["customer_repo"] = customer_repo
    app.extensions["job_repo"] = job_repo
    app.extensions["sync_service"] = sync_engine
    app.extensions["sync_engine"] = sync_engine
    app.extensions["job_dispatcher"] = job_dispatcher
    app.extensions["reporting_service"] = reporting_service

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(upload_bp)
    app.register_blueprint(sync_bp)
    app.register_blueprint(job_bp)
    app.register_blueprint(record_bp)
    app.register_blueprint(frontend_bp)

    _register_error_handlers(app, logger, config)
    return app


def _register_error_handlers(app: Flask, logger: logging.Logger, config: AppConfig) -> None:
    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_exc):
        max_mb = config.max_content_length / (1024 * 1024)
        return error_response(
            "FILE_TOO_LARGE",
            f"Uploaded file exceeds the maximum allowed size of {max_mb:.1f} MB.",
            413,
        )

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        if request.path.startswith("/api/"):
            return error_response(
                exc.name.upper().replace(" ", "_"),
                exc.description or exc.name,
                exc.code or 400,
            )
        return exc

    @app.errorhandler(Exception)
    def handle_unexpected_exception(_exc: Exception):
        logger.exception("Unhandled exception on %s %s", request.method, request.path)
        if request.path.startswith("/api/"):
            return error_response(
                "INTERNAL_ERROR",
                "An unexpected server error occurred.",
                500,
            )
        return "An unexpected server error occurred.", 500
