# SyncFlow — One-Way Cloud Data Synchronization Platform

SyncFlow is a modular **one-way (`Source → Destination`) data synchronization platform** built with a clean adapter architecture. It provides a verified local implementation (`app.py` with Flask + SQLite) and an AWS-ready cloud implementation (`app_aws.py` on EC2 behind Nginx + S3 + AWS Lambda + DynamoDB + SNS + CloudWatch) sharing a single synchronization engine.

## 1. Demo Video

- **Watch the 5-Minute End-to-End Demo Video:** [SyncFlow_Demo.mp4 (Google Drive)](https://drive.google.com/file/d/1GtelQuRrS61nVYIKAYH2_pQeaJvdo9FL/view?usp=drive_link)

The walkthrough covers the problem statement, AWS event-driven architecture (`EC2 → S3 → Lambda → DynamoDB`, CloudWatch, SNS, optional SQS + DLQ), live Forest Green UI walkthrough, and real 3-row CSV synchronization verification (`inserted`, `updated`, and `invalid` row isolation).

> **Verification Status Notice:**  
> - **Implemented & Verified Locally:** `app.py`, SQLite repositories, local file storage, CSV validation, `SyncEngine` synchronization rules, all frontend screens, and automated `pytest` tests.  
> - **AWS Cloud Implementation (`app_aws.py` & Lambda):** Implemented with `S3FileStorage`, `DynamoDBCustomerRepository`, `DynamoDBJobRepository`, `SNSNotificationService`, optional `SQSJobDispatcher`, `aws/lambda/sync_handler.py`, and `aws/infrastructure/template.yaml` (see the Demo Video & Screenshots below for live AWS-mode verification).

---

## 2. Problem Statement

Keeping downstream cloud databases consistent with upstream CSV exports via manual imports causes outdated records, duplicate entries on repeated uploads, accidental overwrites from older exports, and full-batch failures when single rows contain malformed data. SyncFlow automates one-way (`Source → Destination`) validation, idempotent upserts, and audit logging.

---

## 3. Project Objectives

1. Define a consistent destination schema keyed by `customer_id`.
2. Validate incoming CSV headers and row fields cleanly, isolating invalid rows without halting valid rows.
3. Enforce idempotent one-way synchronization (`inserted`, `updated`, `unchanged`, `stale`, `invalid`, `failed`).
4. Prevent stale overwrites and duplicate records across repeated uploads, duplicate S3 events, and Lambda retries.
5. Share identical synchronization rules (`backend/services/sync_engine.py`) across local and AWS execution modes.

---

## 4. Features

- **Idempotent Upserts & Conditional Writes:** Re-uploading the same file produces `unchanged` outcomes with zero duplicates; DynamoDB conditional expressions enforce `attribute_not_exists(customer_id) OR updated_at_ms < :incoming_ms`.
- **Stale & Conflict Protection:** Older incoming records are marked `stale` and never overwrite newer records; matching timestamps with differing field values are flagged as `invalid` conflicts.
- **Deterministic Intra-File Deduplication:** Repeated `customer_id` rows inside a single CSV resolve to the newest valid `updated_at` (with tie warnings).
- **Automated AWS Upload-to-Lambda Flow:** In AWS mode, uploading a CSV creates the `SyncFlowJobs` record (`queued`), stores the CSV in S3 (`uploads/YYYY/MM/DD/<job_id>.csv`), triggers Lambda directly via S3 `ObjectCreated` (with optional SQS mode), and polls job status in the UI.
- **Operations UI:** Overview (with latest sync status & recently synchronized records), Upload & Sync, Synced Records (read-only search & pagination), Sync History, Job Detail, Error Reports, and About.

---

## 5. Architecture Diagram

```mermaid
flowchart TB
    User["Operator Browser"] -->|"HTTP/HTTPS"| Proxy["Nginx Reverse Proxy (Port 80/443)"]
    Proxy -->|"127.0.0.1:5000"| EC2["Flask App (app.py Local / app_aws.py EC2)"]

    subgraph Local["Verified Local Mode (app.py)"]
        EC2 --> LocalFS["LocalFileStorage"]
        EC2 --> LocalEngine["Shared SyncEngine + Validator"]
        LocalEngine --> SQLite[("SQLite DB")]
        LocalEngine --> LocalLog["Rotating File Log"]
    end

    subgraph AWS["Prepared AWS Cloud Pipeline (Default: S3 -> Lambda)"]
        EC2 -->|"1. Create Queued Job"| DDBJobs[("DynamoDB: SyncFlowJobs")]
        EC2 -->|"2. Upload CSV (uploads/YYYY/MM/DD/job_id.csv)"| S3["Amazon S3"]
        S3 -->|"3. ObjectCreated Event"| Lambda["AWS Lambda (aws.lambda.sync_handler.lambda_handler)"]
        Lambda -->|"4. Atomic Job Claim + SyncEngine"| DDBCustomers[("DynamoDB: SyncFlowCustomers")]
        Lambda -->|"5. Update Job & Row Results"| DDBJobs
        Lambda -->|"6. Logs"| CW["Amazon CloudWatch Logs"]
        Lambda -->|"7. Completion / Error Alert"| SNS["Amazon SNS"]
    end
```

---

## 6. AWS Services and Responsibilities

| Service | Responsibility | Implementation Status |
|---|---|---|
| **Amazon EC2** | Hosts `app_aws.py` via Gunicorn (`127.0.0.1:5000`) behind Nginx; serves UI/API, creates initial job in `SyncFlowJobs`, uploads CSVs to S3 | Prepared (`app_aws.py`); not provisioned |
| **Amazon S3** | Stores uploaded CSVs under `uploads/YYYY/MM/DD/<job_id>.csv` and triggers Lambda directly on `s3:ObjectCreated:*` | Adapter prepared (`s3_storage.py`); not provisioned |
| **AWS Lambda** | Independent processor (`aws.lambda.sync_handler.lambda_handler`) executing shared `SyncEngine` with stdlib + `boto3` only | Prepared & mock-tested; not deployed |
| **Amazon DynamoDB** | Stores `SyncFlowCustomers`, `SyncFlowJobs`, `SyncFlowUploads`, `SyncFlowRowResults` with conditional writes | Adapters prepared (`dynamodb_repository.py`); not provisioned |
| **Amazon SNS** | Publishes completion/failure summaries with job ID, filename, counts, and timestamp | Adapter prepared (`notifications.py`); not provisioned |
| **Amazon CloudWatch** | Captures standard Lambda and EC2 logs (`AWS_LOG_LEVEL`) | Logging configured (`cloudwatch_logging.py`); not deployed |
| **Amazon SQS + DLQ** | `SyncDeadLetterQueue` handles failed Lambda invocations; `SyncJobQueue` is **optional** (`EnableSQSBuffer=true`) | Prepared in `template.yaml` & `sync_handler.py`; disabled by default |

---

## 7. Technology Stack

- **Backend:** Python 3.11+, Flask 3, `python-dotenv`, `boto3`, Gunicorn + Nginx (EC2)
- **Frontend:** Vanilla HTML5, CSS3, ES-module JavaScript (XSS-safe `textContent` rendering)
- **Local Storage:** SQLite (`sqlite3`), local filesystem, Python `RotatingFileHandler`
- **Cloud Target (Prepared):** Amazon EC2, S3, Lambda, DynamoDB, SNS, CloudWatch Logs, IAM Roles, CloudFormation
- **Testing:** `pytest` (unit, sync engine, acceptance dataset, API integration, and mocked AWS tests)

---

## 8. Project Folder Structure

```text
1-way/
├── app.py                              # Local Flask entrypoint
├── app_aws.py                          # AWS EC2 Flask entrypoint
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── backend/
│   ├── app_factory.py                  # Shared Flask blueprints & error handlers
│   ├── config.py                       # Env-based Local / AWS config (SyncFlowCustomers, SyncFlowJobs, ...)
│   ├── models/schemas.py               # Domain dataclasses
│   ├── services/
│   │   ├── csv_reader.py
│   │   ├── validator.py
│   │   ├── sync_engine.py              # Single source of truth for sync rules
│   │   ├── sync_service.py             # Compatibility re-export
│   │   └── reporting_service.py
│   ├── adapters/
│   │   ├── interfaces.py
│   │   ├── local_storage.py
│   │   ├── s3_storage.py               # Stdlib + boto3 S3 adapter
│   │   ├── sqlite_repository.py
│   │   ├── dynamodb_repository.py      # Conditional DynamoDB adapters
│   │   ├── job_dispatchers.py
│   │   ├── notifications.py
│   │   └── cloudwatch_logging.py
│   ├── routes/
│   └── utils/
├── aws/
│   ├── __init__.py
│   ├── lambda/
│   │   ├── __init__.py
│   │   └── sync_handler.py             # Independent Lambda event handler
│   ├── infrastructure/template.yaml    # CloudFormation IaC template (unprovisioned)
│   ├── package_lambda.ps1              # PowerShell Lambda ZIP packager
│   ├── package_lambda.sh               # Bash Lambda ZIP packager
│   └── deployment_notes.md             # CloudFormation, Nginx/Gunicorn, and EC2 guide
├── frontend/                           # Responsive HTML, CSS, vanilla JS
├── sample_data/                        # customers.csv & acceptance_mix.csv
├── tests/                              # Local + mocked AWS pytest suite
├── docs/                               # Specs & plans
└── screenshots/                        # Live UI screenshots & architecture diagram
```

---

## 9. Local Setup Instructions (Windows PowerShell)

```powershell
cd c:\Users\Srinivas\Desktop\1-way
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # optional
```

---

## 10. Local Execution Instructions

```powershell
.\.venv\Scripts\python.exe app.py
```

Open **http://127.0.0.1:5000** in your browser.
- Upload [sample_data/customers.csv](file:///c:/Users/Srinivas/Desktop/1-way/sample_data/customers.csv) for the baseline 5-customer sync.
- Upload [sample_data/acceptance_mix.csv](file:///c:/Users/Srinivas/Desktop/1-way/sample_data/acceptance_mix.csv) to verify inserts, updates, stale protection, duplicate handling, and error reporting.

---

## 11. AWS Deployment Architecture

1. Browser connects through **Nginx (port 80/443)** to **Gunicorn (`127.0.0.1:5000`)** running `app_aws.py` on **EC2** (port `5000` is not publicly exposed).
2. `app_aws.py` validates CSV file type/size, creates a `queued` job (`job_id`) in **DynamoDB (`SyncFlowJobs`)**, uploads the CSV to **S3** at `uploads/YYYY/MM/DD/<job_id>.csv`, and returns `202 Accepted` with `job_id`.
3. Browser polls `GET /api/sync-jobs/<job_id>` while **S3 `ObjectCreated`** invokes **AWS Lambda (`aws.lambda.sync_handler.lambda_handler`)** directly (or via SQS if `EnableSQSBuffer=true` and `SQS_QUEUE_URL` is configured).
4. Lambda atomically claims `queued -> processing` in `SyncFlowJobs`, runs `SyncEngine`, performs conditional upserts into `SyncFlowCustomers`, logs metrics to **CloudWatch**, and publishes a summary to **Amazon SNS**.

See [aws/deployment_notes.md](file:///c:/Users/Srinivas/Desktop/1-way/aws/deployment_notes.md) and [aws/infrastructure/template.yaml](file:///c:/Users/Srinivas/Desktop/1-way/aws/infrastructure/template.yaml) for full deployment steps.

---

## 12. Environment Configuration

See [.env.example](file:///c:/Users/Srinivas/Desktop/1-way/.env.example) for all Local and AWS variables (`SYNCFLOW_MODE`, `AWS_REGION`, `AWS_LOG_LEVEL`, `S3_BUCKET_NAME`, `DYNAMODB_CUSTOMERS_TABLE=SyncFlowCustomers`, `DYNAMODB_JOBS_TABLE=SyncFlowJobs`, `DYNAMODB_UPLOADS_TABLE=SyncFlowUploads`, `DYNAMODB_ROW_RESULTS_TABLE=SyncFlowRowResults`, `SNS_TOPIC_ARN`, optional `SQS_QUEUE_URL`). Authentication in AWS relies exclusively on **IAM roles** via `boto3`'s default credential chain — never hardcode access keys.

---

## 13. Testing Instructions

Run all local and mocked AWS tests (no AWS credentials or live AWS resources required):

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 14. Screenshots

### AWS Architecture Diagram
![SyncFlow AWS Architecture](screenshots/architecture-diagram.png)

### Overview Dashboard
![Overview Dashboard](screenshots/dashboard.png)

### Upload & Sync
![Upload and Sync](screenshots/upload-sync.png)

### Synced Records
![Synced Records](screenshots/synced-records.png)

### Sync History & Job Details
![Sync History](screenshots/sync-history.png)
![Sync Job Details](screenshots/job-details.png)

### Error Reports & Runtime Architecture
![Error Reports](screenshots/error-reports.png)
![About SyncFlow](screenshots/about.png)

---

## 15. Future Improvements

- JSON source reader adapter alongside `CSVSourceReader`
- Automated CloudWatch custom metric alarms and AWS Budgets alerts
- CI/CD workflow for automated linting, testing, and Lambda artifact packaging
