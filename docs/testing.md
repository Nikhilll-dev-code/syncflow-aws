# Test Plan — SyncFlow Local MVP

## 1. Unit tests: validation
- Valid complete row passes.
- Optional phone can be empty.
- Missing customer_id fails.
- Blank name fails.
- Invalid email fails.
- Blank city fails.
- Missing updated_at fails.
- Invalid ISO timestamp fails.
- Header names are handled according to documented normalization policy.
- Missing required headers fails at file level.
- Duplicate headers fail cleanly.
- Empty CSV fails cleanly.
- UTF-8 BOM is accepted.

## 2. Unit tests: synchronization
Use a temporary SQLite database per test.
- New customer inserts.
- Existing customer with newer timestamp updates.
- Existing customer with older timestamp is stale and does not overwrite.
- Identical record and timestamp is unchanged.
- Same timestamp with conflicting business values follows documented conflict policy.
- Invalid row is recorded and does not stop later valid rows.
- Reprocessing same file creates no duplicate customer IDs.
- Duplicate customer IDs in one file follow deterministic policy.
- Unexpected row failure is captured without exposing stack trace in API response.
- Counts match persisted row outcomes.

## 3. API integration tests
- Health endpoint returns LOCAL mode.
- Upload accepts valid CSV.
- Upload rejects wrong extension.
- Upload rejects empty file.
- Upload rejects oversized file.
- Sync endpoint rejects unknown upload ID.
- Sync endpoint creates job and returns summary.
- Job detail returns persisted metrics.
- Records endpoint supports search and pagination.
- Errors endpoint returns row-level reasons.
- Dashboard summary uses real database values.
- Unknown job ID returns 404.

## 4. Frontend smoke test
- Dashboard loads with empty database.
- Navigation works.
- Upload file selection works.
- Invalid file shows clear error.
- Valid file uploads.
- Start Sync invokes API once.
- Loading state prevents duplicate clicks.
- Result summary displays correct counts.
- Job history opens job details.
- Records search works.
- Error report displays validation reasons.
- User-provided strings are rendered safely.

## 5. Acceptance dataset
Create a test CSV containing:
- at least 3 valid new customers
- one invalid email
- one missing required field
- one existing customer update with a newer timestamp
- one stale record with an older timestamp
- one unchanged record
- duplicate customer ID rows

Document expected counts for the fixture and assert them in tests.

## 6. Completion report
At the end of implementation, report:
- Python version
- setup and run commands
- test command and pass/fail count
- manual test performed
- known limitations
- confirmation that no AWS resources or credentials were used
