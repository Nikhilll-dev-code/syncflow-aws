"""SyncFlow Local Flask application factory and entrypoint (SQLite + local storage)."""

from __future__ import annotations

from backend.adapters.cloudwatch_logging import configure_app_logging
from backend.adapters.job_dispatchers import LocalJobDispatcher
from backend.adapters.local_storage import LocalFileStorage
from backend.adapters.notifications import LocalNotificationService
from backend.adapters.sqlite_repository import (
    SQLiteCustomerRepository,
    SQLiteJobRepository,
    init_db,
)
from backend.app_factory import build_flask_app
from backend.config import AppConfig
from backend.services.csv_reader import CSVSourceReader
from backend.services.reporting_service import ReportingService
from backend.services.sync_engine import SyncEngine


def create_app(config_overrides: dict | None = None):
    """Create and wire the SyncFlow Flask application with local adapters."""
    config = AppConfig.from_env(config_overrides, default_mode="LOCAL")
    logger = configure_app_logging(mode=config.mode, log_dir=config.log_dir, testing=config.testing)
    init_db(config.database_path)

    file_storage = LocalFileStorage(config.upload_dir)
    customer_repo = SQLiteCustomerRepository(config.database_path)
    job_repo = SQLiteJobRepository(config.database_path)
    source_reader = CSVSourceReader()
    notification_service = LocalNotificationService(logger)

    sync_engine = SyncEngine(
        file_storage=file_storage,
        customer_repo=customer_repo,
        job_repo=job_repo,
        source_reader=source_reader,
        notification_service=notification_service,
        logger=logger,
    )
    job_dispatcher = LocalJobDispatcher(sync_engine)
    reporting_service = ReportingService(customer_repo=customer_repo, job_repo=job_repo)

    return build_flask_app(
        config=config,
        logger=logger,
        file_storage=file_storage,
        customer_repo=customer_repo,
        job_repo=job_repo,
        sync_engine=sync_engine,
        job_dispatcher=job_dispatcher,
        reporting_service=reporting_service,
    )


if __name__ == "__main__":
    cfg = AppConfig.from_env(default_mode="LOCAL")
    application = create_app()
    application.run(
        host=cfg.host,
        port=cfg.port,
        debug=(cfg.app_env == "development"),
    )
