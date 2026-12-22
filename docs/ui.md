# UI Specification — SyncFlow

## 1. Visual direction
Create a polished, modern data-operations dashboard. Prefer a clean light theme with deep navy text, subtle neutral backgrounds, restrained blue accent, green success, amber warning, and red error. Avoid excessive gradients, oversized decoration, or a generic landing-page look.

Use vanilla HTML/CSS/JavaScript. No React, Vue, Angular, or build tooling is required. Use a consistent spacing scale, reusable CSS variables, responsive layout, and accessible controls.

## 2. Global layout
- Left sidebar on desktop with SyncFlow wordmark and navigation:
  - Overview
  - Upload & Sync
  - Synced Records
  - Sync History
  - Error Reports
  - About
- Main content area with page title, short description, and mode indicator `LOCAL MODE`.
- On narrow screens, sidebar collapses into a mobile navigation menu.
- Top area may show a compact system status indicator. Do not imply AWS is connected.

## 3. Dashboard
Show real values fetched from backend APIs, not hardcoded demo numbers:
- Total destination records
- Total sync jobs
- Successful jobs
- Jobs with errors
- Total inserted / updated / invalid rows (where useful)
- Recent sync jobs table

Recent jobs columns:
- File
- Started
- Status
- Rows
- Inserted
- Updated
- Invalid
- Action: View details

Include a helpful empty state when no sync has run yet, with a clear Upload CSV action.

## 4. Upload & Sync
- Drag-and-drop area and normal file picker.
- Accept `.csv` only in local MVP.
- Display selected filename and file size.
- Show required CSV columns.
- Upload button calls backend upload endpoint.
- After successful upload, show uploaded file summary and a clear `Start Sync` button.
- Start Sync calls backend endpoint and shows a processing state.
- On completion, show inserted, updated, unchanged, stale, invalid, and failed counts.
- Provide a link to the job detail page.
- Do not show a fake progress bar. If the backend is synchronous, show a spinner/loading state and then final result. If asynchronous execution is later introduced, show real job status polling.

## 5. Synced Records
- Table of customer records from backend.
- Search by customer ID, name, email, or city.
- Pagination handled by backend or a safe bounded client-side approach.
- Show `customer_id`, `name`, `email`, `phone`, `city`, `source_updated_at`, `synced_at`.
- Clear empty and no-search-results states.
- Records are read-only in this project; do not add edit/delete controls that could suggest reverse synchronization.

## 6. Sync History
- Table of actual jobs.
- Filter by status if practical.
- Each row links to a job detail view.
- Show filename, status, start/end time, total, inserted, updated, unchanged, stale, invalid, failed.

## 7. Job detail and Error Reports
Job detail:
- Job ID and source filename
- Status badge
- Start/end timestamps and duration if available
- Summary metric cards
- Row outcomes table

Error report:
- Row number
- Customer ID when parseable
- Error category
- Human-readable validation/failure reason
- Safe, truncated row preview; do not expose server paths or secrets.

## 8. About
Explain in plain language:
- SyncFlow performs one-way synchronization from CSV source to local destination database.
- Source data is authoritative.
- Current mode is LOCAL.
- Future planned AWS services: S3, SQS, Lambda, DynamoDB, SNS, CloudWatch, IAM, EC2.

## 9. Interaction quality
- Every visible button must work.
- Use confirmation only for destructive or irreversible actions; the MVP has no destructive actions.
- Disable submit buttons while requests are in progress.
- Show inline validation and toast/alert feedback.
- Handle network/API errors gracefully.
- Preserve page usability if the database is empty.
- Use semantic HTML and accessible form labels.
