# SyncFlow AWS Deployment Guide

This guide covers deploying SyncFlow (`app_aws.py` + `aws/lambda/sync_handler.py`) to AWS using the prepared [aws/infrastructure/template.yaml](file:///c:/Users/Srinivas/Desktop/1-way/aws/infrastructure/template.yaml) CloudFormation template or manual AWS Console setup.

> **Status:** Prepared and verified locally with mocked `boto3` tests only — no AWS resources have been provisioned yet.

---

## 1. Architecture Summary

```text
Browser -> EC2 (app_aws.py + Gunicorn)
             ├── Create queued job in DynamoDB (SyncFlowJobs)
             └── Upload CSV to S3 (uploads/YYYY/MM/DD/<job_id>.csv)
                   └── S3 ObjectCreated Event -> AWS Lambda (sync_handler.py)
                                                   ├── SyncEngine + Validator
                                                   ├── Conditional upserts -> DynamoDB
                                                   ├── Logs -> CloudWatch Logs
                                                   └── Summary -> Amazon SNS
```

---

## 2. Step-by-Step Deployment Checklist

1. **Create the S3 Bucket:**
   - Enable default SSE-S3 encryption and block all public access.
   - Uploads are written under `uploads/YYYY/MM/DD/<job_id>.csv`.
2. **Create DynamoDB Tables (On-Demand `PAY_PER_REQUEST`):**
   - `SyncFlowCustomers` — Partition Key: `customer_id` (`S`)
   - `SyncFlowJobs` — Partition Key: `job_id` (`S`)
   - `SyncFlowUploads` — Partition Key: `upload_id` (`S`)
   - `SyncFlowRowResults` — Partition Key: `job_id` (`S`), Sort Key: `row_number` (`N`)
3. **Create the SNS Topic and Confirm Email Subscription:**
   - Create an SNS Standard topic (e.g. `syncflow-notifications`).
   - Add an **Email** subscription with your operator email address.
   - **Important:** Open the AWS confirmation email and click **Confirm subscription** before testing notifications (subscriptions remain `PendingConfirmation` until clicked).
4. **Package & Create the AWS Lambda Function:**
   - Package `aws/` and `backend/` (plus `python-dotenv` if needed; `boto3` is built into the Python 3.11 Lambda runtime) into a ZIP archive.
   - Runtime: **Python 3.11**, Handler: `aws/lambda/sync_handler.lambda_handler`, Timeout: `120s`, Memory: `256 MB`.
   - Set environment variables: `SYNCFLOW_MODE=AWS`, `AWS_LOG_LEVEL=INFO`, `S3_BUCKET_NAME`, `S3_UPLOAD_PREFIX=uploads/`, `DYNAMODB_CUSTOMERS_TABLE`, `DYNAMODB_JOBS_TABLE`, `DYNAMODB_UPLOADS_TABLE`, `DYNAMODB_ROW_RESULTS_TABLE`, `SNS_TOPIC_ARN`.
   - Attach an SQS Dead-Letter Queue (`SyncDeadLetterQueue`) for failed event inspection.
5. **Configure the S3 Event Trigger:**
   - On the S3 bucket → **Properties → Event notifications**, create an `s3:ObjectCreated:*` trigger with prefix `uploads/` and suffix `.csv` pointing to the Lambda function.
6. **Create Least-Privilege IAM Roles (Never Use Access Keys):**
   - **Lambda Execution Role:** `AWSLambdaBasicExecutionRole` + `s3:GetObject`/`s3:HeadObject` on `uploads/*` + `dynamodb:GetItem/PutItem/UpdateItem/BatchWriteItem/Query/Scan` on the 4 tables + `sns:Publish` on the SNS topic + `sqs:SendMessage` on the DLQ.
   - **EC2 Instance Profile Role:** `s3:PutObject`/`GetObject`/`HeadObject` on `uploads/*` + `dynamodb:GetItem/PutItem/UpdateItem/Query/Scan` on the 4 tables + `sns:Publish` (and `sqs:SendMessage` if using optional SQS).
7. **Launch an Amazon EC2 Instance:**
   - Amazon Linux 2023 or Ubuntu 22.04 LTS (`t3.micro` / `t2.micro`), attach the EC2 IAM Instance Profile Role.
8. **Install Python Dependencies on EC2:**
   ```bash
   git clone <your-repo-url>
   cd 1-way
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
9. **Configure Environment Variables on EC2:**
   - Copy `.env.example` to `.env`, set `SYNCFLOW_MODE=AWS`, `SECRET_KEY` (strong random value), `AWS_REGION`, `S3_BUCKET_NAME`, `DYNAMODB_*`, `SNS_TOPIC_ARN`, `HOST=0.0.0.0`, `PORT=5000`.
10. **Run `app_aws.py` with Gunicorn:**
    ```bash
    gunicorn --workers 2 --bind 0.0.0.0:5000 "app_aws:create_aws_app()"
    ```
11. **Configure Security Groups & HTTP/HTTPS Access:**
    - Restrict SSH (`22`) to your IP only; allow HTTP (`80`) / HTTPS (`443`) via Nginx/ALB reverse proxy (or port `5000` during controlled testing).
12. **Verify End-to-End in AWS:**
    - Open the SyncFlow URL → upload `sample_data/customers.csv` → confirm `Upload & Sync` polls until Lambda finishes → verify records in **Synced Records** & DynamoDB → verify CloudWatch Logs → verify SNS email delivery → re-upload `customers.csv` to confirm zero duplicates.

---

## 3. Deploying via CloudFormation (`template.yaml`)

The template at [aws/infrastructure/template.yaml](file:///c:/Users/Srinivas/Desktop/1-way/aws/infrastructure/template.yaml) avoids circular dependencies between S3 and Lambda by pre-constructing the deterministic bucket ARN for IAM and Lambda permissions and setting `DependsOn: SyncLambdaS3Permission` on `UploadsBucket`.

```bash
aws cloudformation deploy \
  --template-file aws/infrastructure/template.yaml \
  --stack-name syncflow-stack \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    ProjectName=syncflow \
    CodeS3Bucket=<your-artifact-bucket> \
    CodeS3Key=artifacts/syncflow-lambda.zip \
    NotificationEmail=<your-email@example.com>
```
