"""Application configuration for SyncFlow (Local and AWS environments)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional in bare AWS Lambda runtime
    load_dotenv = None

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_CUSTOMERS_TABLE = "SyncFlowCustomers"
DEFAULT_JOBS_TABLE = "SyncFlowJobs"
DEFAULT_UPLOADS_TABLE = "SyncFlowUploads"
DEFAULT_ROW_RESULTS_TABLE = "SyncFlowRowResults"


@dataclass(frozen=True)
class AppConfig:
    """Typed runtime configuration loaded from environment variables."""

    app_env: str
    mode: str
    secret_key: str
    database_path: Path
    upload_dir: Path
    log_dir: Path
    max_content_length: int
    host: str
    port: int
    testing: bool = False
    aws_region: str = "ap-south-1"
    aws_log_level: str = "INFO"
    s3_bucket_name: str = ""
    s3_upload_prefix: str = "uploads/"
    sqs_queue_url: str = ""
    dynamodb_customers_table: str = DEFAULT_CUSTOMERS_TABLE
    dynamodb_jobs_table: str = DEFAULT_JOBS_TABLE
    dynamodb_uploads_table: str = DEFAULT_UPLOADS_TABLE
    dynamodb_row_results_table: str = DEFAULT_ROW_RESULTS_TABLE
    sns_topic_arn: str = ""

    @classmethod
    def from_env(cls, overrides: dict | None = None, default_mode: str = "LOCAL") -> "AppConfig":
        """Build configuration from environment and optional overrides."""
        if load_dotenv is not None:
            load_dotenv(PROJECT_ROOT / ".env")
        overrides = overrides or {}

        app_env = str(overrides.get("APP_ENV", os.getenv("APP_ENV", "development")))
        mode = str(overrides.get("SYNCFLOW_MODE", os.getenv("SYNCFLOW_MODE", default_mode))).upper()
        secret_key = str(
            overrides.get("SECRET_KEY", os.getenv("SECRET_KEY", "dev-local-secret-change-me"))
        )

        db_raw = overrides.get("DATABASE_PATH", os.getenv("DATABASE_PATH", "instance/syncflow.db"))
        upload_raw = overrides.get("UPLOAD_DIR", os.getenv("UPLOAD_DIR", "instance/uploads"))
        log_raw = overrides.get("LOG_DIR", os.getenv("LOG_DIR", "logs"))

        max_len_raw = overrides.get(
            "MAX_CONTENT_LENGTH", os.getenv("MAX_CONTENT_LENGTH", "5242880")
        )
        host = str(overrides.get("HOST", os.getenv("HOST", "127.0.0.1")))
        port_raw = overrides.get("PORT", os.getenv("PORT", "5000"))
        testing = bool(overrides.get("TESTING", False))

        raw_prefix = str(overrides.get("S3_UPLOAD_PREFIX", os.getenv("S3_UPLOAD_PREFIX", "uploads/")))
        normalized_prefix = raw_prefix.strip("/")
        s3_upload_prefix = f"{normalized_prefix}/" if normalized_prefix else ""

        return cls(
            app_env=app_env,
            mode=mode,
            secret_key=secret_key,
            database_path=_resolve_path(db_raw),
            upload_dir=_resolve_path(upload_raw),
            log_dir=_resolve_path(log_raw),
            max_content_length=int(max_len_raw),
            host=host,
            port=int(port_raw),
            testing=testing,
            aws_region=str(overrides.get("AWS_REGION", os.getenv("AWS_REGION", "ap-south-1"))),
            aws_log_level=str(
                overrides.get("AWS_LOG_LEVEL", os.getenv("AWS_LOG_LEVEL", "INFO"))
            ).upper(),
            s3_bucket_name=str(overrides.get("S3_BUCKET_NAME", os.getenv("S3_BUCKET_NAME", ""))).strip(),
            s3_upload_prefix=s3_upload_prefix,
            sqs_queue_url=str(overrides.get("SQS_QUEUE_URL", os.getenv("SQS_QUEUE_URL", ""))).strip(),
            dynamodb_customers_table=str(
                overrides.get(
                    "DYNAMODB_CUSTOMERS_TABLE",
                    os.getenv("DYNAMODB_CUSTOMERS_TABLE", DEFAULT_CUSTOMERS_TABLE),
                )
            ).strip()
            or DEFAULT_CUSTOMERS_TABLE,
            dynamodb_jobs_table=str(
                overrides.get(
                    "DYNAMODB_JOBS_TABLE",
                    os.getenv("DYNAMODB_JOBS_TABLE", DEFAULT_JOBS_TABLE),
                )
            ).strip()
            or DEFAULT_JOBS_TABLE,
            dynamodb_uploads_table=str(
                overrides.get(
                    "DYNAMODB_UPLOADS_TABLE",
                    os.getenv("DYNAMODB_UPLOADS_TABLE", DEFAULT_UPLOADS_TABLE),
                )
            ).strip()
            or DEFAULT_UPLOADS_TABLE,
            dynamodb_row_results_table=str(
                overrides.get(
                    "DYNAMODB_ROW_RESULTS_TABLE",
                    os.getenv("DYNAMODB_ROW_RESULTS_TABLE", DEFAULT_ROW_RESULTS_TABLE),
                )
            ).strip()
            or DEFAULT_ROW_RESULTS_TABLE,
            sns_topic_arn=str(overrides.get("SNS_TOPIC_ARN", os.getenv("SNS_TOPIC_ARN", ""))).strip(),
        )

    def validate_aws_config(self, require_sqs: bool = False) -> None:
        """Validate required AWS resource identifiers are configured via environment variables."""
        missing: list[str] = []
        if not self.s3_bucket_name:
            missing.append("S3_BUCKET_NAME")
        if require_sqs and not self.sqs_queue_url:
            missing.append("SQS_QUEUE_URL")
        if not self.dynamodb_customers_table:
            missing.append("DYNAMODB_CUSTOMERS_TABLE")
        if not self.dynamodb_jobs_table:
            missing.append("DYNAMODB_JOBS_TABLE")
        if missing:
            raise RuntimeError(
                f"Missing required AWS environment variable(s): {', '.join(missing)}"
            )


def _resolve_path(raw_path: str | Path) -> Path:
    path = Path(raw_path)
    if path.is_absolute():
        return path
    return (PROJECT_ROOT / path).resolve()
