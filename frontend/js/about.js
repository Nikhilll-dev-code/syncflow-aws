import { initShell } from "/js/api.js";

async function initAbout() {
  const health = await initShell("about");
  const modeSummaryEl = document.getElementById("about-mode-summary");
  if (!modeSummaryEl || !health || !health.mode) return;

  if (health.mode === "AWS") {
    modeSummaryEl.textContent =
      "The application is currently running in AWS MODE (EC2 Flask API + Amazon S3 uploads + AWS Lambda + Amazon DynamoDB + Amazon SNS + CloudWatch Logs). All business rules live inside the shared SyncEngine:";
  } else {
    modeSummaryEl.textContent =
      "The application is currently running in LOCAL MODE with no AWS connections or cloud credentials. All business rules live inside the shared SyncEngine backed by clean adapter boundaries:";
  }
}

initAbout();
