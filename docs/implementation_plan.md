# Implementation Plan — Local First

## Working agreement
Build one phase at a time. At the end of each phase:
- run automated tests
- run the app or relevant command
- summarize files changed
- report exact test results
- list known limitations
- do not proceed to the next phase without approval

## Phase 0 — Workspace inspection and plan
- Inspect existing files before modifying anything.
- Confirm Python version.
- Present final folder structure and implementation sequence.
- Do not overwrite existing user files.
Acceptance: owner approves plan.

## Phase 1 — Backend foundation
- Create Flask app factory or clean app initialization.
- Add configuration loading.
- Add SQLite connection helper and schema initialization.
- Add health endpoint.
- Add structured error responses.
- Add logging.
Acceptance:
- app starts locally
- `GET /api/health` returns status and mode LOCAL
- database initializes automatically
- tests pass

## Phase 2 — CSV upload and validation
- Add safe CSV upload endpoint.
- Add CSV reader and schema validator.
- Add synthetic sample CSV.
- Test valid, missing-header, empty, malformed, oversized, and wrong-extension files.
Acceptance:
- valid file is stored safely
- invalid file-level inputs are rejected with useful errors
- row-level validation produces reasons

## Phase 3 — Synchronization engine
- Implement repository interface and SQLite adapter.
- Implement insert/update/unchanged/stale/conflict rules.
- Implement job and row-result persistence.
- Ensure duplicate IDs do not create duplicate destination records.
Acceptance:
- all sync service tests pass
- reprocessing same file produces no duplicate records
- newer timestamp updates existing record
- older timestamp cannot overwrite newer data
- invalid rows do not block valid rows

## Phase 4 — API and reporting
- Implement sync job creation/execution and retrieval endpoints.
- Implement dashboard summary, job list/detail, row outcomes, records search/pagination, errors.
Acceptance:
- API integration tests pass
- counts reconcile with row-level outcomes
- no hardcoded dashboard metrics

## Phase 5 — Frontend
- Build responsive navigation and all screens in `docs/ui.md`.
- Connect every screen to real Flask APIs.
- Implement loading, empty, error, and success states.
- Ensure all buttons and links work.
Acceptance:
- upload → start sync → view job → view records/errors works end-to-end
- dashboard reflects database values
- mobile layout usable
- no mock data in production UI

## Phase 6 — Quality and documentation
- Add/complete tests.
- Add sample data and usage instructions.
- Verify `.gitignore` and `.env.example`.
- Run full test suite and manual smoke test.
Acceptance:
- fresh setup works using README instructions
- all tests pass
- app is explainable and documented

## Phase 7 — Cloud migration (later, explicit approval required)
Do not start this phase now. First produce a cloud design and cost review. Then implement AWS adapters and infrastructure only after owner approval:
1. S3 storage adapter
2. DynamoDB repository
3. SQS job dispatch and Lambda consumer
4. CloudWatch logs/metrics
5. SNS notifications
6. IAM least-privilege policies
7. EC2 deployment
Acceptance:
- controlled end-to-end AWS test
- resource cleanup plan
- cost review and budget alerts
