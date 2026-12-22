"""Amazon DynamoDB repository adapters with conditional writes and atomic job claims."""

from __future__ import annotations

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from backend.models.schemas import CustomerRecord, SyncJob, SyncRowResult, UploadRecord
from backend.services.sync_engine import ConditionalWriteConflictError
from backend.utils.time_utils import iso_to_epoch_ms


class DynamoDBCustomerRepository:
    """Persists and queries destination customer records in Amazon DynamoDB."""

    def __init__(
        self,
        table_name: str,
        region_name: str = "ap-south-1",
        dynamodb_resource=None,
    ) -> None:
        if not table_name:
            raise ValueError("DynamoDB customers table name is required.")
        resource = dynamodb_resource or boto3.resource("dynamodb", region_name=region_name)
        self._table = resource.Table(table_name)

    def get_by_id(self, customer_id: str) -> CustomerRecord | None:
        response = self._table.get_item(Key={"customer_id": customer_id})
        item = response.get("Item")
        if not item:
            return None
        return _item_to_customer(item)

    def upsert(self, record: CustomerRecord) -> None:
        """Conditionally insert or update a customer only when destination is absent or older."""
        incoming_ms = iso_to_epoch_ms(record.source_updated_at)
        try:
            self._table.put_item(
                Item={
                    "customer_id": record.customer_id,
                    "name": record.name,
                    "email": record.email,
                    "phone": record.phone or "",
                    "city": record.city,
                    "updated_at": record.source_updated_at,
                    "source_updated_at": record.source_updated_at,
                    "updated_at_ms": incoming_ms,
                    "synced_at": record.synced_at,
                    "source_file": record.source_file,
                    "sync_job_id": record.sync_job_id,
                },
                ConditionExpression=(
                    "attribute_not_exists(customer_id) "
                    "OR attribute_not_exists(updated_at_ms) "
                    "OR updated_at_ms < :incoming_ms"
                ),
                ExpressionAttributeValues={":incoming_ms": incoming_ms},
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "ConditionalCheckFailedException":
                raise ConditionalWriteConflictError(
                    f"Destination record for '{record.customer_id}' already has an equal or newer timestamp."
                ) from exc
            raise

    def list_customers(
        self, query: str = "", page: int = 1, page_size: int = 20
    ) -> tuple[list[CustomerRecord], int]:
        items = _scan_all(self._table)
        clean_query = query.strip().lower()
        if clean_query:
            items = [
                item
                for item in items
                if clean_query in str(item.get("customer_id", "")).lower()
                or clean_query in str(item.get("name", "")).lower()
                or clean_query in str(item.get("email", "")).lower()
                or clean_query in str(item.get("city", "")).lower()
            ]

        items.sort(key=lambda item: str(item.get("customer_id", "")))
        total = len(items)
        offset = (page - 1) * page_size
        page_items = items[offset : offset + page_size]
        return [_item_to_customer(item) for item in page_items], total

    def list_recent_customers(self, limit: int = 5) -> list[CustomerRecord]:
        items = _scan_all(self._table)
        items.sort(key=lambda item: str(item.get("synced_at", "")), reverse=True)
        return [_item_to_customer(item) for item in items[:limit]]

    def count_customers(self) -> int:
        count = 0
        kwargs: dict = {"Select": "COUNT"}
        while True:
            response = self._table.scan(**kwargs)
            count += int(response.get("Count", 0))
            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                break
            kwargs["ExclusiveStartKey"] = last_key
        return count


class DynamoDBJobRepository:
    """Persists uploads, sync jobs, and row outcomes in Amazon DynamoDB tables."""

    def __init__(
        self,
        uploads_table_name: str,
        jobs_table_name: str,
        row_results_table_name: str,
        region_name: str = "ap-south-1",
        dynamodb_resource=None,
    ) -> None:
        if not (uploads_table_name and jobs_table_name and row_results_table_name):
            raise ValueError("DynamoDB uploads, jobs, and row_results table names are required.")
        resource = dynamodb_resource or boto3.resource("dynamodb", region_name=region_name)
        self._uploads = resource.Table(uploads_table_name)
        self._jobs = resource.Table(jobs_table_name)
        self._row_results = resource.Table(row_results_table_name)

    def create_upload(self, upload: UploadRecord) -> None:
        self._uploads.put_item(
            Item={
                "upload_id": upload.upload_id,
                "original_filename": upload.original_filename,
                "stored_filename": upload.stored_filename,
                "size_bytes": int(upload.size_bytes),
                "status": upload.status,
                "created_at": upload.created_at,
            }
        )

    def get_upload(self, upload_id: str) -> UploadRecord | None:
        response = self._uploads.get_item(Key={"upload_id": upload_id})
        item = response.get("Item")
        if not item:
            return None
        return UploadRecord(
            upload_id=str(item["upload_id"]),
            original_filename=str(item["original_filename"]),
            stored_filename=str(item["stored_filename"]),
            size_bytes=int(item["size_bytes"]),
            status=str(item["status"]),
            created_at=str(item["created_at"]),
        )

    def try_claim_upload(self, upload_id: str) -> bool:
        try:
            self._uploads.update_item(
                Key={"upload_id": upload_id},
                UpdateExpression="SET #st = :processing",
                ConditionExpression="attribute_exists(upload_id) AND #st = :uploaded",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues={
                    ":processing": "processing",
                    ":uploaded": "uploaded",
                },
            )
            return True
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "ConditionalCheckFailedException":
                return False
            raise

    def mark_upload_status(self, upload_id: str, status: str) -> None:
        self._uploads.update_item(
            Key={"upload_id": upload_id},
            UpdateExpression="SET #st = :status",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":status": status},
        )

    def create_job(self, job: SyncJob) -> None:
        self._jobs.put_item(Item=_job_to_item(job))

    def try_claim_job(self, job_id: str, started_at: str) -> bool:
        """Atomically transition a job from 'queued' to 'processing'."""
        try:
            self._jobs.update_item(
                Key={"job_id": job_id},
                UpdateExpression="SET #st = :processing, started_at = :started_at",
                ConditionExpression="attribute_exists(job_id) AND #st = :queued",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues={
                    ":processing": "processing",
                    ":queued": "queued",
                    ":started_at": started_at,
                },
            )
            return True
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "ConditionalCheckFailedException":
                return False
            raise

    def update_job(self, job: SyncJob) -> None:
        self._jobs.put_item(Item=_job_to_item(job))

    def get_job(self, job_id: str) -> SyncJob | None:
        response = self._jobs.get_item(Key={"job_id": job_id})
        item = response.get("Item")
        if not item:
            return None
        return _item_to_job(item)

    def list_jobs(
        self, status: str = "", page: int = 1, page_size: int = 20
    ) -> tuple[list[SyncJob], int]:
        items = _scan_all(self._jobs)
        clean_status = status.strip()
        if clean_status:
            items = [item for item in items if str(item.get("status", "")) == clean_status]

        items.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
        total = len(items)
        offset = (page - 1) * page_size
        page_items = items[offset : offset + page_size]
        return [_item_to_job(item) for item in page_items], total

    def add_row_results(self, job_id: str, results: list[SyncRowResult]) -> None:
        if not results:
            return
        job = self.get_job(job_id)
        original_filename = job.original_filename if job else ""
        job_created_at = job.created_at if job else ""

        with self._row_results.batch_writer() as batch:
            for r in results:
                item: dict = {
                    "job_id": job_id,
                    "row_number": int(r.row_number),
                    "outcome": r.outcome,
                    "original_filename": original_filename,
                    "job_created_at": job_created_at,
                }
                if r.customer_id is not None:
                    item["customer_id"] = r.customer_id
                if r.reason is not None:
                    item["reason"] = r.reason
                if r.row_preview is not None:
                    item["row_preview"] = r.row_preview
                batch.put_item(Item=item)

    def list_job_rows(
        self, job_id: str, outcome: str = "", page: int = 1, page_size: int = 50
    ) -> tuple[list[SyncRowResult], int]:
        items = _query_by_job(self._row_results, job_id)
        clean_outcome = outcome.strip()
        if clean_outcome:
            items = [item for item in items if str(item.get("outcome", "")) == clean_outcome]

        items.sort(key=lambda item: int(item["row_number"]))
        total = len(items)
        offset = (page - 1) * page_size
        page_items = items[offset : offset + page_size]
        return [
            SyncRowResult(
                row_number=int(item["row_number"]),
                customer_id=item.get("customer_id"),
                outcome=item["outcome"],
                reason=item.get("reason"),
                row_preview=item.get("row_preview"),
            )
            for item in page_items
        ], total

    def list_errors(
        self, job_id: str = "", page: int = 1, page_size: int = 50
    ) -> tuple[list[dict[str, str | int | None]], int]:
        clean_job_id = job_id.strip()
        if clean_job_id:
            items = _query_by_job(self._row_results, clean_job_id)
        else:
            items = _scan_all(self._row_results)

        error_items = [
            item for item in items if item.get("outcome") in {"invalid", "failed"}
        ]
        error_items.sort(
            key=lambda item: (
                str(item.get("job_created_at", "")),
                -int(item.get("row_number", 0)),
            ),
            reverse=True,
        )

        total = len(error_items)
        offset = (page - 1) * page_size
        page_items = error_items[offset : offset + page_size]
        return [
            {
                "job_id": item["job_id"],
                "original_filename": item.get("original_filename", ""),
                "job_created_at": item.get("job_created_at", ""),
                "row_number": int(item["row_number"]),
                "customer_id": item.get("customer_id"),
                "outcome": item["outcome"],
                "reason": item.get("reason"),
                "row_preview": item.get("row_preview"),
            }
            for item in page_items
        ], total

    def get_job_aggregates(self) -> dict[str, int]:
        jobs = _scan_all(self._jobs)
        aggregates = {
            "total_jobs": len(jobs),
            "completed_jobs": 0,
            "jobs_with_errors": 0,
            "failed_jobs": 0,
            "total_inserted": 0,
            "total_updated": 0,
            "total_invalid": 0,
            "total_failed": 0,
        }
        for job in jobs:
            status = job.get("status")
            if status == "completed":
                aggregates["completed_jobs"] += 1
            elif status == "completed_with_errors":
                aggregates["jobs_with_errors"] += 1
            elif status == "failed":
                aggregates["failed_jobs"] += 1

            aggregates["total_inserted"] += int(job.get("inserted", job.get("inserted_count", 0)))
            aggregates["total_updated"] += int(job.get("updated", job.get("updated_count", 0)))
            aggregates["total_invalid"] += int(job.get("invalid", job.get("invalid_count", 0)))
            aggregates["total_failed"] += int(job.get("failed", job.get("failed_count", 0)))
        return aggregates


def _scan_all(table) -> list[dict]:
    items: list[dict] = []
    kwargs: dict = {}
    while True:
        response = table.scan(**kwargs)
        items.extend(response.get("Items", []))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break
        kwargs["ExclusiveStartKey"] = last_key
    return items


def _query_by_job(table, job_id: str) -> list[dict]:
    items: list[dict] = []
    kwargs: dict = {"KeyConditionExpression": Key("job_id").eq(job_id)}
    while True:
        response = table.query(**kwargs)
        items.extend(response.get("Items", []))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break
        kwargs["ExclusiveStartKey"] = last_key
    return items


def _item_to_customer(item: dict) -> CustomerRecord:
    return CustomerRecord(
        customer_id=str(item["customer_id"]),
        name=str(item["name"]),
        email=str(item["email"]),
        phone=str(item.get("phone") or ""),
        city=str(item["city"]),
        source_updated_at=str(item.get("source_updated_at") or item.get("updated_at") or ""),
        synced_at=str(item["synced_at"]),
        source_file=str(item.get("source_file") or ""),
        sync_job_id=str(item.get("sync_job_id") or ""),
    )


def _job_to_item(job: SyncJob) -> dict:
    item: dict = {
        "job_id": job.job_id,
        "upload_id": job.upload_id,
        "file_name": job.original_filename,
        "original_filename": job.original_filename,
        "stored_filename": job.stored_filename,
        "status": job.status,
        "total_rows": int(job.total_rows),
        "inserted": int(job.inserted_count),
        "updated": int(job.updated_count),
        "unchanged": int(job.unchanged_count),
        "stale": int(job.stale_count),
        "invalid": int(job.invalid_count),
        "failed": int(job.failed_count),
        "inserted_count": int(job.inserted_count),
        "updated_count": int(job.updated_count),
        "unchanged_count": int(job.unchanged_count),
        "stale_count": int(job.stale_count),
        "invalid_count": int(job.invalid_count),
        "failed_count": int(job.failed_count),
        "created_at": job.created_at,
    }
    if job.started_at is not None:
        item["started_at"] = job.started_at
    if job.completed_at is not None:
        item["completed_at"] = job.completed_at
    if job.error_summary is not None:
        item["error_summary"] = job.error_summary
    return item


def _item_to_job(item: dict) -> SyncJob:
    return SyncJob(
        job_id=str(item["job_id"]),
        upload_id=str(item["upload_id"]),
        original_filename=str(item.get("original_filename") or item.get("file_name") or ""),
        stored_filename=str(item["stored_filename"]),
        status=str(item["status"]),
        started_at=item.get("started_at"),
        completed_at=item.get("completed_at"),
        total_rows=int(item.get("total_rows", 0)),
        inserted_count=int(item.get("inserted_count", item.get("inserted", 0))),
        updated_count=int(item.get("updated_count", item.get("updated", 0))),
        unchanged_count=int(item.get("unchanged_count", item.get("unchanged", 0))),
        stale_count=int(item.get("stale_count", item.get("stale", 0))),
        invalid_count=int(item.get("invalid_count", item.get("invalid", 0))),
        failed_count=int(item.get("failed_count", item.get("failed", 0))),
        error_summary=item.get("error_summary"),
        created_at=str(item["created_at"]),
    )
