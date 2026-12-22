# Product Requirements — SyncFlow

## 1. Product overview
**Name:** SyncFlow  
**Project statement:** CC0505 — Simple One-Way Data Synchronization Pipeline  
**Purpose:** Keep a cloud-destination-style dataset consistent with a source dataset by reading source records, validating them, and inserting or updating records using stable unique IDs.

The first deliverable is a fully working local implementation. Cloud integration is a later phase and must use real AWS services.

## 2. Problem
Manual exports/imports leave destination records stale. SyncFlow provides a repeatable workflow that takes a source CSV, validates each row, and synchronizes accepted records into a destination database. It records outcomes so users can understand what happened.

## 3. Users and primary workflow
A single project operator:
1. Opens the dashboard.
2. Uploads a customer CSV.
3. Sees upload/file details.
4. Starts synchronization.
5. Watches the job status and summary.
6. Opens the records view to verify destination data.
7. Opens failed-row details to see validation reasons.
8. Re-uploads a file to verify idempotency and updates.

## 4. Initial dataset
Use customer records. The CSV header must contain:
- `customer_id` — required string, unique business key
- `name` — required non-empty string
- `email` — required valid email-like value
- `phone` — optional string
- `city` — required non-empty string
- `updated_at` — required ISO-8601 timestamp, preferably UTC

Example:
`C101,Rahul,rahul@example.com,9876543210,Hyderabad,2026-12-20T10:00:00Z`

Do not use real personal customer data. Use synthetic sample data only.

## 5. Synchronization rules
- Source is authoritative; direction is source → destination only.
- `customer_id` is the stable unique key.
- A new ID is inserted.
- An existing ID with a newer `updated_at` is updated.
- An existing ID with the same timestamp and same business values is unchanged/skipped.
- An incoming record with an older `updated_at` must not overwrite a newer destination record; report it as stale/skipped.
- Same ID repeated within one file: process deterministically. Keep the row with the newest valid `updated_at`; if timestamps tie, keep the last row and record a warning in the job details. Do not create duplicates.
- Invalid rows are rejected individually; valid rows in the same file continue.
- A row with missing/invalid `customer_id` cannot be synchronized.
- Do not delete destination records just because they are absent from a source file.
- Reprocessing the same file must not create duplicate destination records.
- Use database transactions at a sensible unit of work. A malformed row must not corrupt other valid rows.

## 6. Job statuses and metrics
Each sync job records:
- job_id
- original_filename
- stored_filename
- status: `queued`, `processing`, `completed`, `completed_with_errors`, or `failed`
- started_at and completed_at (UTC ISO-8601)
- total_rows
- inserted_count
- updated_count
- unchanged_count
- stale_count
- invalid_count
- failed_count
- concise error_summary when applicable

Definitions:
- `total_rows`: number of data rows excluding header.
- `inserted_count`: new destination records created.
- `updated_count`: existing records updated because source timestamp is newer and values differ.
- `unchanged_count`: records identical to destination.
- `stale_count`: incoming records older than destination.
- `invalid_count`: rows rejected by schema/business validation.
- `failed_count`: valid rows that encountered an unexpected processing/storage error.

Status:
- `completed`: all rows processed without invalid or failed rows.
- `completed_with_errors`: at least one invalid or failed row, but job processing completed.
- `failed`: job-level failure prevented normal processing.
- `queued` and `processing`: transient states.

## 7. Required screens
1. Dashboard: aggregate counts, latest job, recent jobs, system mode LOCAL.
2. Upload: choose CSV, show file name/size, upload, and start sync.
3. Sync job detail: status, progress/result metrics, timestamps, row-level outcomes.
4. Records: searchable/paginated customer destination records.
5. Errors: invalid/failed row number, customer ID if available, reason, and safe row summary.
6. Settings/About: show local mode and supported CSV schema; no credential entry in local phase.

## 8. Non-functional requirements
- Simple, responsive interface suitable for desktop and mobile.
- Clear empty, loading, success, partial-success, and error states.
- Accessible labels, keyboard focus, readable contrast.
- Backend validation is authoritative.
- Never expose local filesystem paths to the browser.
- Limit upload size via configuration; default 5 MB.
- Use synthetic sample data.
- Provide clear user-facing error messages without stack traces.
- Log technical exceptions server-side.
- Keep code readable and suitable for a student to explain in a project viva.

## 9. Out of scope for local MVP
- AWS resource creation and cloud deployment
- Authentication/roles
- Two-way synchronization
- Automatic deletion propagation
- Real-time change data capture
- Multi-tenant architecture
- Distributed workers/queues
- AI/ML features
- Payments or external notification providers

## 10. Future AWS mapping
| Local implementation | Future AWS component |
|---|---|
| local source file storage | Amazon S3 |
| SQLite destination adapter | Amazon DynamoDB |
| Flask-triggered local job | S3 event → SQS → Lambda |
| local job execution | AWS Lambda |
| local log file / job metrics | Amazon CloudWatch |
| local notification interface/log | Amazon SNS |
| local configuration and developer identity | IAM roles/policies |
| Flask app host | Amazon EC2 |

The local implementation is a functional development mode, not an AWS simulation.
