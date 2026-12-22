#!/usr/bin/env bash
# Package SyncFlow AWS Lambda deployment ZIP (Linux/macOS)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAGE_DIR="$REPO_ROOT/dist/lambda_stage"
TARGET_ZIP="$REPO_ROOT/dist/syncflow-lambda.zip"

rm -rf "$STAGE_DIR" "$TARGET_ZIP"
mkdir -p "$STAGE_DIR"

cp -r "$REPO_ROOT/aws" "$STAGE_DIR/aws"
cp -r "$REPO_ROOT/backend" "$STAGE_DIR/backend"

find "$STAGE_DIR" -type d -name "__pycache__" -exec rm -rf {} +
rm -rf "$STAGE_DIR/aws/infrastructure" \
       "$STAGE_DIR/aws/deployment_notes.md" \
       "$STAGE_DIR/aws/package_lambda.ps1" \
       "$STAGE_DIR/aws/package_lambda.sh"

(cd "$STAGE_DIR" && zip -r "$TARGET_ZIP" .)
rm -rf "$STAGE_DIR"

echo "Created Lambda deployment package: $TARGET_ZIP"
