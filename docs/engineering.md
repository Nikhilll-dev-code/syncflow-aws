# Engineering Specification — SyncFlow

## 1. Architecture
Use a simple layered monolith for the local MVP:

Browser (HTML/CSS/vanilla JS)
→ Flask routes/API
→ application services (upload, sync, reporting)
→ adapters (local filesystem, SQLite repository, local logger)
→ SQLite database and local upload directory.

The synchronization business rules must not depend directly on Flask request objects, SQLite SQL statements, or filesystem paths.

## 2. Suggested repository layout
```text
SyncFlow/
  app.py
  requirements.txt
  .env.example
  .gitignore
  README.md
  frontend/
    index.html
    upload.html
    records.html
    history.html
    errors.html
    css/styles.css
    js/api.js
    js/dashboard.js
    js/upload.js
    js/records.js
    js/history.js
    js/job-detail.js
  backend/
    __init__.py
    config.py
    routes/
      __init__.py
      dashboard_routes.py
      upload_routes.py
      sync_routes.py
      record_routes.py
      job_routes.py
    services/
      __init__.py
      csv_reader.py
      validator.py
      sync_service.py
      reporting_service.py
    repositories/
      __init__.py
      interfaces.py
      sqlite_customer_repository.py
      sqlite_job_repository.py
    storage/
      __init__.py
      local_file_storage.py
    models/
      __init__.py
      schemas.py
    utils/
      __init__.py
      time_utils.py
      logging_config.py
  instance/
    syncflow.db
    uploads/
  logs/
    syncflow.log
  sample_data/
    customers.csv
  tests/
    conftest.py
    test_validator.py
    test_sync_service.py
    test_api.py
```
The agent may adjust filenames if it preserves the separation of concerns and all required behavior.

## 3. Runtime and dependencies
- Python 3.10+ (prefer a currently supported stable Python available on the developer machine).
- Flask
- python-dotenv
- pytest
- Optional: email-validator only if the agent documents why it is needed; otherwise use a small clear email validation function.
- SQLite is built into Python.
- Avoid pandas for this small CSV workflow; Python `csv` module is sufficient.
- Avoid AWS SDK (`boto3`) in local MVP unless it is only listed in a separate future requirements file. No AWS calls now.
- Pin compatible dependency ranges or versions in requirements.txt.
- Provide Windows PowerShell instructions.

## 4. Configuration
Use environment variables with safe defaults:
- `APP_ENV=development`
- `SECRET_KEY` (development fallback only; warn in README not for production)
- `DATABASE_PATH=instance/syncflow.db`
- `UPLOAD_DIR=instance/uploads`
- `LOG_DIR=logs`
- `MAX_CONTENT_LENGTH=5242880`
- `PORT=5000`

Never commit real secrets. Include `.env.example`, not `.env`. Add `.env`, database files, uploads, logs, virtual environments, and Python cache to `.gitignore`.

## 5. SQLite schema
### customers
- `customer_id TEXT PRIMARY KEY`
- `name TEXT NOT NULL`
- `email TEXT NOT NULL`
- `phone TEXT`
- `city TEXT NOT NULL`
- `source_updated_at TEXT NOT NULL`
- `synced_at TEXT NOT NULL`

### sync_jobs
- `job_id TEXT PRIMARY KEY` (UUID string)
- `original_filename TEXT NOT NULL`
- `stored_filename TEXT NOT NULL`
- `status TEXT NOT NULL`
- `started_at TEXT`
- `completed_at TEXT`
- `total_rows INTEGER NOT NULL DEFAULT 0`
- `inserted_count INTEGER NOT NULL DEFAULT 0`
- `updated_count INTEGER NOT NULL DEFAULT 0`
- `unchanged_count INTEGER NOT NULL DEFAULT 0`
- `stale_count INTEGER NOT NULL DEFAULT 0`
- `invalid_count INTEGER NOT NULL DEFAULT 0`
- `failed_count INTEGER NOT NULL DEFAULT 0`
- `error_summary TEXT`
- `created_at TEXT NOT NULL`

### sync_row_results
- `id INTEGER PRIMARY KEY AUTOINCREMENT`
- `job_id TEXT NOT NULL`
- `row_number INTEGER NOT NULL`
- `customer_id TEXT`
- `outcome TEXT NOT NULL` (`inserted`, `updated`, `unchanged`, `stale`, `invalid`, `failed`)
- `reason TEXT`
- `row_preview TEXT`
- foreign key to sync_jobs(job_id)

Create indexes for job lookup and customer search where useful. Enable SQLite foreign keys. Use transactions.

## 6. CSV parsing and validation
- Parse with Python `csv.DictReader`, UTF-8 with optional BOM handling (`utf-8-sig`).
- Require exactly the expected required headers; allow optional `phone`.
- Reject missing headers at file/job level with a clear error.
- Strip surrounding whitespace from values.
- Validate required values: customer_id, name, email, city, updated_at.
- Validate email format reasonably (not a full RFC parser).
- Parse `updated_at` as ISO-8601; normalize to UTC ISO-8601 string.
- Treat malformed row values as row-level invalid; continue processing other rows.
- Protect against duplicate header names and blank files.
- Keep a bounded safe preview of invalid rows; avoid storing excessive/raw content.

## 7. Synchronization algorithm
For each parsed row:
1. Validate the row.
2. If invalid, record `invalid` with row number and reason; continue.
3. Check whether the customer ID already exists.
4. If absent, insert and record `inserted`.
5. If present, compare normalized source timestamp with stored `source_updated_at`.
6. If incoming timestamp is older, record `stale`.
7. If timestamp is equal and business fields are equal, record `unchanged`.
8. If timestamp is newer, update record and `synced_at`; record `updated`.
9. If timestamp is equal but business fields differ, do not silently overwrite. Record as invalid/conflict with a clear reason, or define a deterministic policy and document it. Preferred policy: classify as `invalid` with reason `Conflicting values for the same customer_id and updated_at`.
10. Unexpected per-row persistence exceptions increment `failed_count`, log exception details server-side, and allow subsequent rows to continue when safe.

For repeated customer IDs inside one input file:
- Normalize and validate all rows first or maintain a per-file latest-record map.
- Select newest valid timestamp for processing.
- For equal timestamps, last row wins but record a warning/outcome for superseded duplicates.
- Ensure counts reconcile with row-level outcomes. Document the exact duplicate-row reporting policy.

Use parameterized SQL. Use SQLite UPSERT or explicit select/insert/update inside a transaction. Keep repository methods separate from sync service.

## 8. API contract
Use JSON responses and consistent error shape:
`{ "error": { "code": "ERROR_CODE", "message": "Human-readable message" } }`

Endpoints:
- `GET /api/health` → `{status, mode}`
- `GET /api/dashboard/summary` → aggregate record/job counts and latest jobs
- `POST /api/uploads` multipart field `file` → validates extension/size, stores safely, returns `upload_id`, filename, size, status
- `POST /api/sync-jobs` JSON `{ "upload_id": "..." }` → creates and executes a sync job; returns job summary
- `GET /api/sync-jobs` → paginated job list
- `GET /api/sync-jobs/<job_id>` → job metrics and metadata
- `GET /api/sync-jobs/<job_id>/rows` → row-level results
- `GET /api/records?q=&page=&page_size=` → paginated/searchable destination records
- `GET /api/errors` → paginated invalid/failed row results, optionally filter by job ID

Use appropriate HTTP status codes. Validate IDs and pagination parameters. Do not expose stored filesystem paths.

## 9. Local file storage
- Store uploads under configured `UPLOAD_DIR`.
- Use a UUID or secure random stored filename; preserve original filename only as metadata.
- Use `werkzeug.utils.secure_filename` as an additional safeguard, not as the only unique naming mechanism.
- Reject non-CSV file extensions and empty files.
- Never accept a path from the client.
- Do not execute or render uploaded file contents as HTML.

## 10. Logging and observability
- Use Python `logging` with console and rotating file handler if practical.
- Include job_id in log messages.
- Log job start/end, file metadata, counts, and unexpected exceptions.
- Do not log secrets or full customer rows.
- UI metrics must come from persisted job records.

## 11. Error handling and reliability
- Distinguish file-level errors from row-level errors.
- A bad row should not abort the entire file.
- A missing/invalid header should fail the job cleanly.
- Ensure a job cannot be run twice simultaneously for the same upload unless explicitly supported.
- Use safe database transactions and close connections correctly.
- Add maximum upload size and bounded pagination.
- Provide a development-only debug mode; do not expose stack traces to users.

## 12. Future AWS adapter boundaries
Plan these interfaces without implementing cloud behavior now:
- `FileStorage`: `save_upload`, `open_file`, `delete_file` → later `S3FileStorage`.
- `CustomerRepository`: `get_by_id`, `upsert`, `list/search` → later `DynamoDBCustomerRepository`.
- `JobRepository`: create/update/get/list jobs → later local persistence or DynamoDB depending final design.
- `JobDispatcher`: execute local job now → later SQS/Lambda dispatch.
- `NotificationService`: local log/console now → later SNS.
- `Metrics/Logging`: Python logging now → later CloudWatch integration.

Keep the core `SyncService` independent of these concrete adapters.

## 13. Security
- No AWS credentials or secrets in source code.
- Do not add a credentials form.
- Restrict upload types and size.
- Use parameterized SQL.
- Escape user-provided values when rendering in the browser; use `textContent`, not unsafe `innerHTML` for uploaded values.
- Do not expose local absolute paths.
- Add CSRF protection only if session-based state-changing routes are introduced; document the decision.
- Bind Flask to localhost during local development by default.

## 14. Future AWS migration (not part of local phase)
Expected cloud path:
Browser → Flask on EC2 → upload to S3 → S3 notification to SQS → Lambda event source mapping → validate/process → DynamoDB. CloudWatch captures logs/metrics; SNS sends notifications; IAM roles grant least-privilege access.

Important: S3 event notifications should target SQS (or a supported direct Lambda path if architecture is intentionally changed). Avoid accidental event loops. Use idempotency and account for at-least-once event delivery. For large files, Lambda should process bounded batches or use chunking; do not assume an arbitrarily large CSV fits in one invocation.

Do not provision AWS resources until the owner explicitly approves the cloud phase and reviews cost estimates.
