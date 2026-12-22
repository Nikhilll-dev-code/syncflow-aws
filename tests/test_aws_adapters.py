"""Mocked unit and integration tests for AWS adapters, app_aws.py, and Lambda handler.

These tests use in-memory fake boto3 clients/resources and never touch live AWS.
"""

from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path

from botocore.exceptions import ClientError

from app_aws import create_aws_app
from backend.adapters.dynamodb_repository import (
    DynamoDBCustomerRepository,
    DynamoDBJobRepository,
)
from backend.adapters.job_dispatchers import SQSJobDispatcher
from backend.adapters.notifications import SNSNotificationService
from backend.adapters.s3_storage import S3FileStorage
from backend.models.schemas import SyncJob


def _load_lambda_module():
    handler_path = Path(__file__).resolve().parent.parent / "aws" / "lambda" / "sync_handler.py"
    spec = importlib.util.spec_from_file_location("syncflow_lambda_handler", handler_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.metadata: dict[tuple[str, str], dict[str, str]] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, Metadata: dict | None = None, **_kwargs):
        self.objects[(Bucket, Key)] = Body
        self.metadata[(Bucket, Key)] = {str(k).lower(): str(v) for k, v in (Metadata or {}).items()}
        return {"ETag": "fake-etag"}

    def head_object(self, Bucket: str, Key: str):
        if (Bucket, Key) not in self.objects:
            raise ClientError(
                {"Error": {"Code": "404", "Message": "Not found"}}, "HeadObject"
            )
        return {"Metadata": dict(self.metadata.get((Bucket, Key), {}))}

    def get_object(self, Bucket: str, Key: str):
        data = self.objects.get((Bucket, Key))
        if data is None:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": "Not found"}}, "GetObject"
            )
        return {"Body": io.BytesIO(data)}

    def delete_object(self, Bucket: str, Key: str):
        self.objects.pop((Bucket, Key), None)
        self.metadata.pop((Bucket, Key), None)
        return {}


class FakeBatchWriter:
    def __init__(self, table: "FakeDynamoTable") -> None:
        self._table = table

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def put_item(self, Item: dict):
        self._table.put_item(Item=Item)


class FakeDynamoTable:
    def __init__(self, key_fields: tuple[str, ...]) -> None:
        self._key_fields = key_fields
        self.items: dict[tuple, dict] = {}

    def _key_tuple(self, key_dict: dict) -> tuple:
        return tuple(key_dict[k] for k in self._key_fields)

    def get_item(self, Key: dict):
        item = self.items.get(self._key_tuple(Key))
        return {"Item": dict(item)} if item is not None else {}

    def put_item(self, Item: dict, ConditionExpression: str | None = None, ExpressionAttributeValues: dict | None = None):
        key_tuple = self._key_tuple(Item)
        existing = self.items.get(key_tuple)
        if ConditionExpression and existing is not None:
            incoming_ms = (ExpressionAttributeValues or {}).get(":incoming_ms")
            existing_ms = existing.get("updated_at_ms")
            if existing_ms is not None and incoming_ms is not None and not (existing_ms < incoming_ms):
                raise ClientError(
                    {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Condition failed"}},
                    "PutItem",
                )
        self.items[key_tuple] = dict(Item)
        return {}

    def update_item(
        self,
        Key: dict,
        UpdateExpression: str,
        ExpressionAttributeNames: dict,
        ExpressionAttributeValues: dict,
        ConditionExpression: str | None = None,
    ):
        key_tuple = self._key_tuple(Key)
        existing = self.items.get(key_tuple)
        if ConditionExpression:
            expected_status = ExpressionAttributeValues.get(":uploaded") or ExpressionAttributeValues.get(":queued")
            if existing is None or existing.get("status") != expected_status:
                raise ClientError(
                    {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Condition failed"}},
                    "UpdateItem",
                )
        if existing is None:
            existing = dict(Key)
        attr_name = ExpressionAttributeNames["#st"]
        new_val = ExpressionAttributeValues.get(":processing") or ExpressionAttributeValues.get(":status")
        existing[attr_name] = new_val
        if ":started_at" in ExpressionAttributeValues:
            existing["started_at"] = ExpressionAttributeValues[":started_at"]
        self.items[key_tuple] = existing
        return {}

    def scan(self, **kwargs):
        all_items = [dict(v) for v in self.items.values()]
        if kwargs.get("Select") == "COUNT":
            return {"Count": len(all_items)}
        return {"Items": all_items}

    def query(self, **_kwargs):
        # Extract job_id condition value by inspecting boto3 Condition object values or fallback.
        cond = _kwargs.get("KeyConditionExpression")
        target_job_id = None
        if cond is not None and hasattr(cond, "_values"):
            target_job_id = cond._values[1]
        matched = [
            dict(v)
            for v in self.items.values()
            if target_job_id is None or v.get("job_id") == target_job_id
        ]
        return {"Items": matched}

    def batch_writer(self):
        return FakeBatchWriter(self)


class FakeDynamoResource:
    def __init__(self) -> None:
        self.tables = {
            "customers": FakeDynamoTable(("customer_id",)),
            "uploads": FakeDynamoTable(("upload_id",)),
            "jobs": FakeDynamoTable(("job_id",)),
            "row_results": FakeDynamoTable(("job_id", "row_number")),
        }

    def Table(self, name: str) -> FakeDynamoTable:
        return self.tables[name]


class FakeSQSClient:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    def send_message(self, QueueUrl: str, MessageBody: str):
        self.messages.append({"QueueUrl": QueueUrl, "MessageBody": MessageBody})
        return {"MessageId": f"msg-{len(self.messages)}"}


class FakeSNSClient:
    def __init__(self) -> None:
        self.published: list[dict] = []

    def publish(self, TopicArn: str, Subject: str, Message: str):
        self.published.append({"TopicArn": TopicArn, "Subject": Subject, "Message": Message})
        return {"MessageId": f"sns-{len(self.published)}"}


def _aws_config_overrides() -> dict:
    return {
        "APP_ENV": "testing",
        "TESTING": True,
        "SYNCFLOW_MODE": "AWS",
        "AWS_REGION": "ap-south-1",
        "S3_BUCKET_NAME": "unit-test-bucket",
        "S3_UPLOAD_PREFIX": "uploads/",
        "SQS_QUEUE_URL": "https://sqs.ap-south-1.amazonaws.com/000000000000/test-queue",
        "DYNAMODB_CUSTOMERS_TABLE": "customers",
        "DYNAMODB_UPLOADS_TABLE": "uploads",
        "DYNAMODB_JOBS_TABLE": "jobs",
        "DYNAMODB_ROW_RESULTS_TABLE": "row_results",
        "SNS_TOPIC_ARN": "arn:aws:sns:ap-south-1:000000000000:test-topic",
    }


def test_s3_storage_and_sns_adapter():
    s3 = FakeS3Client()
    storage = S3FileStorage(bucket_name="unit-test-bucket", prefix="uploads/", s3_client=s3)

    stored = storage.save_upload(io.BytesIO(b"\xef\xbb\xbfcustomer_id,name\nC1,A\n"), "test.csv")
    assert stored.stored_filename.startswith("uploads/")
    assert stored.stored_filename.endswith(".csv")
    with storage.open_text(stored.stored_filename) as stream:
        content = stream.read()
    assert content.startswith("customer_id,name")

    storage.delete_file(stored.stored_filename)
    try:
        storage.open_text(stored.stored_filename)
        assert False, "Expected FileNotFoundError after delete"
    except FileNotFoundError:
        pass

    sns = FakeSNSClient()
    notifier = SNSNotificationService(topic_arn="arn:aws:sns:ap-south-1:0:topic", sns_client=sns)
    notifier.notify_job_finished(
        SyncJob(
            job_id="j1",
            upload_id="u1",
            original_filename="test.csv",
            stored_filename="uploads/u1.csv",
            status="completed",
            created_at="2026-12-22T00:00:00Z",
            total_rows=1,
            inserted_count=1,
        )
    )
    assert len(sns.published) == 1
    assert "j1" in sns.published[0]["Message"]


def test_aws_flask_app_upload_enqueue_and_lambda_execution():
    s3 = FakeS3Client()
    ddb = FakeDynamoResource()
    sqs = FakeSQSClient()
    sns = FakeSNSClient()
    overrides = _aws_config_overrides()

    aws_app = create_aws_app(
        overrides,
        s3_client=s3,
        dynamodb_resource=ddb,
        sqs_client=sqs,
        sns_client=sns,
    )
    client = aws_app.test_client()

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok", "mode": "AWS"}

    csv_bytes = (
        b"customer_id,name,email,phone,city,updated_at\n"
        b"C101,Rahul,rahul@example.com,9876543210,Hyderabad,2026-12-20T10:00:00Z\n"
        b"C102,Bad,not-email,9876543211,Chennai,2026-12-20T11:00:00Z\n"
    )
    upload_resp = client.post(
        "/api/uploads",
        data={"file": (io.BytesIO(csv_bytes), "cloud_batch.csv")},
        content_type="multipart/form-data",
    )
    assert upload_resp.status_code == 202
    upload_payload = upload_resp.get_json()
    job_id = upload_payload["job_id"]
    assert upload_payload["status"] == "queued"
    assert upload_payload["mode"] == "AWS"
    assert len(sqs.messages) == 1

    # Duplicate dispatch via /api/sync-jobs for same upload is rejected with 409
    assert client.post("/api/sync-jobs", json={"upload_id": upload_payload["upload_id"]}).status_code == 409

    # Invoke AWS Lambda handler with the SQS message
    lambda_mod = _load_lambda_module()
    sqs_event = {
        "Records": [
            {
                "messageId": "msg-1",
                "eventSource": "aws:sqs",
                "body": sqs.messages[0]["MessageBody"],
            }
        ]
    }
    lambda_result = lambda_mod.lambda_handler(
        sqs_event,
        None,
        config_overrides=overrides,
        s3_client=s3,
        dynamodb_resource=ddb,
        sns_client=sns,
    )
    assert lambda_result["processed_count"] == 1
    assert lambda_result["batchItemFailures"] == []
    assert len(sns.published) == 1

    # Verify EC2 Flask API now reads persisted DynamoDB job & customer records
    job_detail = client.get(f"/api/sync-jobs/{job_id}").get_json()
    assert job_detail["status"] == "completed_with_errors"
    assert job_detail["inserted_count"] == 1
    assert job_detail["invalid_count"] == 1

    records = client.get("/api/records?q=Hyderabad").get_json()
    assert records["total"] == 1
    assert records["items"][0]["customer_id"] == "C101"
    assert records["items"][0]["sync_job_id"] == job_id
    assert records["items"][0]["source_file"] == "cloud_batch.csv"

    errors = client.get(f"/api/errors?job_id={job_id}").get_json()
    assert errors["total"] == 1
    assert errors["items"][0]["customer_id"] == "C102"


def test_aws_direct_s3_upload_and_duplicate_s3_event_idempotency():
    s3 = FakeS3Client()
    ddb = FakeDynamoResource()
    sns = FakeSNSClient()
    overrides = _aws_config_overrides()
    overrides["SQS_QUEUE_URL"] = ""  # Direct S3 ObjectCreated -> Lambda mode without SQS

    aws_app = create_aws_app(
        overrides,
        s3_client=s3,
        dynamodb_resource=ddb,
        sns_client=sns,
    )
    client = aws_app.test_client()

    csv_bytes = (
        b"customer_id,name,email,phone,city,updated_at\n"
        b"C801,Kiran,kiran@example.com,9876543214,Bengaluru,2026-12-20T14:00:00Z\n"
    )
    resp = client.post(
        "/api/uploads",
        data={"file": (io.BytesIO(csv_bytes), "direct_s3.csv")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 202
    job_id = resp.get_json()["job_id"]

    # Confirm dated S3 key uploads/YYYY/MM/DD/<job_id>.csv was created
    keys = [key for (_bucket, key) in s3.objects.keys()]
    assert len(keys) == 1
    s3_key = keys[0]
    assert s3_key.startswith("uploads/") and s3_key.endswith(f"/{job_id}.csv")

    # Deliver duplicate S3 ObjectCreated events for the same object
    lambda_mod = _load_lambda_module()
    s3_event = {
        "Records": [
            {
                "eventSource": "aws:s3",
                "s3": {
                    "bucket": {"name": "unit-test-bucket"},
                    "object": {"key": s3_key, "size": len(csv_bytes), "eTag": "etag-1"},
                },
            }
        ]
    }
    first = lambda_mod.lambda_handler(
        s3_event, None, config_overrides=overrides, s3_client=s3, dynamodb_resource=ddb, sns_client=sns
    )
    second = lambda_mod.lambda_handler(
        s3_event, None, config_overrides=overrides, s3_client=s3, dynamodb_resource=ddb, sns_client=sns
    )
    assert first["jobs"][0]["inserted_count"] == 1
    assert second["jobs"][0]["job_id"] == job_id
    # Second duplicate S3 delivery must NOT re-publish SNS or re-insert
    assert len(sns.published) == 1
    assert DynamoDBCustomerRepository("customers", dynamodb_resource=ddb).count_customers() == 1


def test_lambda_handles_s3_event_via_sqs_and_reports_dlq_partial_failure():
    s3 = FakeS3Client()
    ddb = FakeDynamoResource()
    sns = FakeSNSClient()
    overrides = _aws_config_overrides()
    lambda_mod = _load_lambda_module()

    s3.put_object(
        Bucket="unit-test-bucket",
        Key="uploads/s3_auto.csv",
        Body=(
            b"customer_id,name,email,phone,city,updated_at\n"
            b"C500,Sita,sita@example.com,,Vizag,2026-12-21T09:00:00Z\n"
        ),
    )

    mixed_event = {
        "Records": [
            {
                "messageId": "good-s3-msg",
                "eventSource": "aws:sqs",
                "body": json.dumps(
                    {
                        "Records": [
                            {
                                "eventSource": "aws:s3",
                                "s3": {
                                    "bucket": {"name": "unit-test-bucket"},
                                    "object": {"key": "uploads/s3_auto.csv", "size": 95},
                                },
                            }
                        ]
                    }
                ),
            },
            {
                "messageId": "bad-msg-for-dlq",
                "eventSource": "aws:sqs",
                "body": json.dumps({"unexpected": True}),
            },
        ]
    }

    result = lambda_mod.lambda_handler(
        mixed_event,
        None,
        config_overrides=overrides,
        s3_client=s3,
        dynamodb_resource=ddb,
        sns_client=sns,
    )
    assert result["processed_count"] == 1
    assert result["batchItemFailures"] == [{"itemIdentifier": "bad-msg-for-dlq"}]

    cust_repo = DynamoDBCustomerRepository("customers", dynamodb_resource=ddb)
    assert cust_repo.get_by_id("C500") is not None
    job_repo = DynamoDBJobRepository("uploads", "jobs", "row_results", dynamodb_resource=ddb)
    assert job_repo.get_job_aggregates()["completed_jobs"] == 1


def test_dynamodb_conditional_writes_and_atomic_job_claim():
    from backend.models.schemas import CustomerRecord
    from backend.services.sync_engine import ConditionalWriteConflictError

    ddb = FakeDynamoResource()
    cust_repo = DynamoDBCustomerRepository("customers", dynamodb_resource=ddb)
    job_repo = DynamoDBJobRepository("uploads", "jobs", "row_results", dynamodb_resource=ddb)

    # Initial insert succeeds
    cust_repo.upsert(
        CustomerRecord(
            customer_id="C700",
            name="Asha",
            email="asha@example.com",
            phone="",
            city="Kochi",
            source_updated_at="2026-12-20T12:00:00Z",
            synced_at="2026-12-22T00:00:00Z",
            source_file="batch1.csv",
            sync_job_id="job-1",
        )
    )

    # Stale timestamp fails conditional write
    try:
        cust_repo.upsert(
            CustomerRecord(
                customer_id="C700",
                name="Asha Old",
                email="asha@example.com",
                phone="",
                city="OldCity",
                source_updated_at="2026-12-20T10:00:00Z",
                synced_at="2026-12-22T00:01:00Z",
            )
        )
        assert False, "Expected ConditionalWriteConflictError for stale write"
    except ConditionalWriteConflictError:
        pass

    # Equal timestamp fails conditional write (protects against conflicting equal-timestamp overwrites)
    try:
        cust_repo.upsert(
            CustomerRecord(
                customer_id="C700",
                name="Asha Conflict",
                email="asha@example.com",
                phone="",
                city="ConflictCity",
                source_updated_at="2026-12-20T12:00:00Z",
                synced_at="2026-12-22T00:01:00Z",
            )
        )
        assert False, "Expected ConditionalWriteConflictError for equal-timestamp overwrite"
    except ConditionalWriteConflictError:
        pass

    # Newer timestamp succeeds
    cust_repo.upsert(
        CustomerRecord(
            customer_id="C700",
            name="Asha Newer",
            email="asha@example.com",
            phone="",
            city="Pune",
            source_updated_at="2026-12-20T13:00:00Z",
            synced_at="2026-12-22T00:02:00Z",
            source_file="batch2.csv",
            sync_job_id="job-2",
        )
    )
    stored = cust_repo.get_by_id("C700")
    assert stored is not None
    assert stored.city == "Pune"
    assert stored.sync_job_id == "job-2"

    # Atomic job claim succeeds only once
    job_repo.create_job(
        SyncJob(
            job_id="job-claim-1",
            upload_id="u-1",
            original_filename="f.csv",
            stored_filename="uploads/2026/12/22/job-claim-1.csv",
            status="queued",
            created_at="2026-12-22T00:00:00Z",
        )
    )
    assert job_repo.try_claim_job("job-claim-1", "2026-12-22T00:00:01Z") is True
    assert job_repo.try_claim_job("job-claim-1", "2026-12-22T00:00:02Z") is False


def test_aws_dashboard_summary_and_cloudformation_template():
    s3 = FakeS3Client()
    ddb = FakeDynamoResource()
    sns = FakeSNSClient()
    overrides = _aws_config_overrides()
    overrides["SQS_QUEUE_URL"] = ""

    aws_app = create_aws_app(overrides, s3_client=s3, dynamodb_resource=ddb, sns_client=sns)
    client = aws_app.test_client()

    csv_bytes = (
        b"customer_id,name,email,phone,city,updated_at\n"
        b"C901,Riya,riya@example.com,9988776655,Pune,2026-12-21T10:00:00Z\n"
    )
    up = client.post(
        "/api/uploads",
        data={"file": (io.BytesIO(csv_bytes), "dash.csv")},
        content_type="multipart/form-data",
    )
    job_id = up.get_json()["job_id"]
    s3_key = [k for (_b, k) in s3.objects.keys()][0]

    lambda_mod = _load_lambda_module()
    lambda_mod.lambda_handler(
        {"Records": [{"eventSource": "aws:s3", "s3": {"bucket": {"name": "unit-test-bucket"}, "object": {"key": s3_key}}}]},
        None,
        config_overrides=overrides,
        s3_client=s3,
        dynamodb_resource=ddb,
        sns_client=sns,
    )

    summary = client.get("/api/dashboard/summary").get_json()
    assert summary["mode"] == "AWS"
    assert summary["total_customers"] == 1
    assert summary["latest_job"]["job_id"] == job_id
    assert len(summary["recent_records"]) == 1
    assert summary["recent_records"][0]["customer_id"] == "C901"

    template_path = Path(__file__).resolve().parent.parent / "aws" / "infrastructure" / "template.yaml"
    template_text = template_path.read_text(encoding="utf-8")
    for required_fragment in [
        "Default: SyncFlowCustomers",
        "Default: SyncFlowJobs",
        "Default: SyncFlowUploads",
        "Default: SyncFlowRowResults",
        "EnableSQSBuffer:",
        "UseDirectS3Trigger:",
        "UseSQSBuffer:",
        "Handler: aws.lambda.sync_handler.lambda_handler",
        "SyncLambdaSQSEventSource:",
        "CustomersTable:",
        "JobsTable:",
        "SyncNotificationsTopic:",
        "SyncLambdaRole:",
        "SyncProcessorFunction:",
        "SyncLambdaS3Permission:",
        "UploadsBucket:",
        "DependsOn: SyncLambdaS3Permission",
        "EC2AppRole:",
        "EC2InstanceProfile:",
    ]:
        assert required_fragment in template_text
    # Ensure no invalid s3:HeadObject IAM action and no circular UploadsBucket refs
    assert "s3:HeadObject" not in template_text
    assert "!Ref UploadsBucket" not in template_text.split("UploadsBucket:")[0]
    assert "UploadsBucket.Arn" not in template_text.split("UploadsBucket:")[0]


def test_config_canonical_dynamodb_defaults_and_lambda_package_imports():
    import importlib
    import subprocess
    import sys

    from backend.adapters.s3_storage import _sanitize_filename
    from backend.config import AppConfig

    cfg = AppConfig.from_env({"S3_BUCKET_NAME": "test-bucket"}, default_mode="AWS")
    cfg.validate_aws_config(require_sqs=False)
    assert cfg.dynamodb_customers_table == "SyncFlowCustomers"
    assert cfg.dynamodb_jobs_table == "SyncFlowJobs"
    assert cfg.dynamodb_uploads_table == "SyncFlowUploads"
    assert cfg.dynamodb_row_results_table == "SyncFlowRowResults"
    assert cfg.host == "127.0.0.1"

    assert _sanitize_filename("../../my customer list!.csv") == "my_customer_list_.csv"

    # Verify exact CloudFormation Handler dotted path imports cleanly
    mod = importlib.import_module("aws.lambda.sync_handler")
    assert callable(mod.lambda_handler)

    # Verify aws.lambda.sync_handler loads even when werkzeug & dotenv are absent (bare Lambda runtime)
    probe = (
        "import sys, importlib; "
        "sys.modules['dotenv'] = None; sys.modules['werkzeug'] = None; sys.modules['werkzeug.utils'] = None; "
        "m = importlib.import_module('aws.lambda.sync_handler'); "
        "assert callable(m.lambda_handler)"
    )
    res = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr

