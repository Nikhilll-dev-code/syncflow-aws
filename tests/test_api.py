"""API and frontend route integration tests for SyncFlow."""

from __future__ import annotations

import io
from pathlib import Path


def _upload_bytes(client, content: bytes, filename: str = "customers.csv"):
    return client.post(
        "/api/uploads",
        data={"file": (io.BytesIO(content), filename)},
        content_type="multipart/form-data",
    )


def test_health_and_frontend_pages(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok", "mode": "LOCAL"}

    for route in ["/", "/upload", "/records", "/history", "/job", "/errors", "/about"]:
        page_resp = client.get(route)
        assert page_resp.status_code == 200


def test_upload_validation_errors(client):
    # Missing file
    assert client.post("/api/uploads").status_code == 400

    # Wrong extension
    wrong_ext = _upload_bytes(client, b"a,b\n1,2\n", "data.txt")
    assert wrong_ext.status_code == 400
    assert wrong_ext.get_json()["error"]["code"] == "INVALID_FILE_TYPE"

    # Empty file
    empty_resp = _upload_bytes(client, b"", "empty.csv")
    assert empty_resp.status_code == 400
    assert empty_resp.get_json()["error"]["code"] == "EMPTY_FILE"

    # Oversized file (> 1024 bytes in test config)
    oversized = _upload_bytes(client, b"x" * 2048, "big.csv")
    assert oversized.status_code == 413
    assert oversized.get_json()["error"]["code"] == "FILE_TOO_LARGE"


def test_end_to_end_upload_sync_records_errors_and_dashboard(client):
    csv_bytes = (
        b"customer_id,name,email,phone,city,updated_at\n"
        b"C101,Rahul,rahul@example.com,9876543210,Hyderabad,2026-12-20T10:00:00Z\n"
        b"C102,Priya,bad-email,9876543211,Chennai,2026-12-20T11:00:00Z\n"
        b"C103,Arjun,arjun@example.com,9876543212,Mumbai,2026-12-20T12:00:00Z\n"
    )
    upload_resp = _upload_bytes(client, csv_bytes, "batch.csv")
    assert upload_resp.status_code == 201
    upload_data = upload_resp.get_json()
    upload_id = upload_data["upload_id"]
    assert upload_data["original_filename"] == "batch.csv"
    assert "stored_filename" not in upload_data

    # Unknown upload ID returns 404
    missing_sync = client.post("/api/sync-jobs", json={"upload_id": "does-not-exist"})
    assert missing_sync.status_code == 404

    # Start sync
    sync_resp = client.post("/api/sync-jobs", json={"upload_id": upload_id})
    assert sync_resp.status_code == 201
    job = sync_resp.get_json()
    job_id = job["job_id"]
    assert job["status"] == "completed_with_errors"
    assert job["total_rows"] == 3
    assert job["inserted_count"] == 2
    assert job["invalid_count"] == 1

    # Duplicate sync request for same upload is rejected cleanly
    dup_sync = client.post("/api/sync-jobs", json={"upload_id": upload_id})
    assert dup_sync.status_code == 409

    # Job detail & unknown job ID
    detail_resp = client.get(f"/api/sync-jobs/{job_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.get_json()["inserted_count"] == 2
    assert client.get("/api/sync-jobs/missing-job-id").status_code == 404

    # Row outcomes
    rows_resp = client.get(f"/api/sync-jobs/{job_id}/rows")
    assert rows_resp.status_code == 200
    assert rows_resp.get_json()["total"] == 3

    # Records search & pagination
    rec_resp = client.get("/api/records?q=Hyderabad&page=1&page_size=10")
    assert rec_resp.status_code == 200
    rec_data = rec_resp.get_json()
    assert rec_data["total"] == 1
    assert rec_data["items"][0]["customer_id"] == "C101"

    # Errors endpoint
    err_resp = client.get(f"/api/errors?job_id={job_id}")
    assert err_resp.status_code == 200
    err_data = err_resp.get_json()
    assert err_data["total"] == 1
    assert err_data["items"][0]["customer_id"] == "C102"
    assert "email format is invalid" in err_data["items"][0]["reason"]
    # Ensure no filesystem paths leak into error payloads
    assert str(Path.cwd()) not in str(err_data)

    # Dashboard summary reflects real database counts
    dash_resp = client.get("/api/dashboard/summary")
    assert dash_resp.status_code == 200
    dash = dash_resp.get_json()
    assert dash["mode"] == "LOCAL"
    assert dash["total_customers"] == 2
    assert dash["total_jobs"] == 1
    assert dash["jobs_with_errors"] == 1
    assert dash["total_inserted"] == 2
    assert dash["total_invalid"] == 1


def test_file_level_header_error_marks_job_failed(client):
    bad_csv = b"customer_id,name,email\nC1,Test,test@example.com\n"
    upload_resp = _upload_bytes(client, bad_csv, "missing_cols.csv")
    assert upload_resp.status_code == 201
    upload_id = upload_resp.get_json()["upload_id"]

    sync_resp = client.post("/api/sync-jobs", json={"upload_id": upload_id})
    assert sync_resp.status_code == 201
    job = sync_resp.get_json()
    assert job["status"] == "failed"
    assert "Missing required CSV column" in job["error_summary"]

