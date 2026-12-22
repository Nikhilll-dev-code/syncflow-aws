"""SyncFlow AWS EC2 Flask application factory and entrypoint (S3 + DynamoDB + SNS + optional SQS)."""

from __future__ import annotations

from backend.adapters.cloudwatch_logging import configure_app_logging
from backend.adapters.dynamodb_repository import (
    DynamoDBCustomerRepository,
    DynamoDBJobRepository,
)
from backend.adapters.job_dispatchers import S3EventJobDispatcher, SQSJobDispatcher
from backend.adapters.notifications import SNSNotificationService
from backend.adapters.s3_storage import S3FileStorage
from backend.app_factory import build_flask_app
from backend.config import AppConfig
from backend.services.csv_reader import CSVSourceReader
from backend.services.reporting_service import ReportingService
from backend.services.sync_engine import SyncEngine


def create_aws_app(
    config_overrides: dict | None = None,
    *,
    s3_client=None,
    dynamodb_resource=None,
    sqs_client=None,
    sns_client=None,
):
    """Create and wire the EC2-hosted SyncFlow Flask application with AWS adapters.

    Uses IAM roles / boto3 default credential chain; never hardcodes AWS keys.
    Optional boto3 client/resource overrides are supported for unit tests.
    """
    config = AppConfig.from_env(config_overrides, default_mode="AWS")
    config.validate_aws_config(require_sqs=False)
    logger = configure_app_logging(
        mode=config.mode,
        log_dir=config.log_dir,
        testing=config.testing,
        aws_log_level=config.aws_log_level,
    )

    file_storage = S3FileStorage(
        bucket_name=config.s3_bucket_name,
        prefix=config.s3_upload_prefix,
        region_name=config.aws_region,
        s3_client=s3_client,
    )
    customer_repo = DynamoDBCustomerRepository(
        table_name=config.dynamodb_customers_table,
        region_name=config.aws_region,
        dynamodb_resource=dynamodb_resource,
    )
    job_repo = DynamoDBJobRepository(
        uploads_table_name=config.dynamodb_uploads_table,
        jobs_table_name=config.dynamodb_jobs_table,
        row_results_table_name=config.dynamodb_row_results_table,
        region_name=config.aws_region,
        dynamodb_resource=dynamodb_resource,
    )
    source_reader = CSVSourceReader()
    notification_service = SNSNotificationService(
        topic_arn=config.sns_topic_arn,
        region_name=config.aws_region,
        sns_client=sns_client,
        logger=logger,
    )

    sync_engine = SyncEngine(
        file_storage=file_storage,
        customer_repo=customer_repo,
        job_repo=job_repo,
        source_reader=source_reader,
        notification_service=notification_service,
        logger=logger,
    )

    if config.sqs_queue_url:
        job_dispatcher = SQSJobDispatcher(
            queue_url=config.sqs_queue_url,
            bucket_name=config.s3_bucket_name,
            job_repo=job_repo,
            region_name=config.aws_region,
            sqs_client=sqs_client,
            logger=logger,
        )
    else:
        job_dispatcher = S3EventJobDispatcher(job_repo=job_repo, logger=logger)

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
    cfg = AppConfig.from_env(default_mode="AWS")
    application = create_aws_app()
    application.run(
        host=cfg.host,
        port=cfg.port,
        debug=False,
    )
