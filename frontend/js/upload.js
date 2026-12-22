import {
  apiRequest,
  clearAlert,
  createStatusBadge,
  formatBytes,
  initShell,
  showAlert,
} from "/js/api.js";

initShell("upload");

const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("csv-file-input");
const selectedBox = document.getElementById("selected-file-box");
const selectedNameEl = document.getElementById("selected-file-name");
const selectedSizeEl = document.getElementById("selected-file-size");
const uploadBtn = document.getElementById("upload-btn");

const readyCard = document.getElementById("ready-to-sync-card");
const uploadedNameEl = document.getElementById("uploaded-file-name");
const uploadedIdEl = document.getElementById("uploaded-id");
const uploadedSizeEl = document.getElementById("uploaded-size");
const startSyncBtn = document.getElementById("start-sync-btn");

const resultCard = document.getElementById("sync-result-card");
const alertEl = document.getElementById("upload-alert");

let selectedFile = null;
let currentUpload = null;
let isUploading = false;
let isSyncing = false;

function handleFileSelection(file) {
  clearAlert(alertEl);
  if (!file) return;

  if (!file.name.toLowerCase().endsWith(".csv")) {
    selectedFile = null;
    selectedBox.classList.add("hidden");
    showAlert(alertEl, "Please select a file with a .csv extension.", "error");
    return;
  }

  selectedFile = file;
  selectedNameEl.textContent = file.name;
  selectedSizeEl.textContent = formatBytes(file.size);
  selectedBox.classList.remove("hidden");
  readyCard.classList.add("hidden");
  resultCard.classList.add("hidden");
  currentUpload = null;
}

fileInput.addEventListener("change", (event) => {
  const file = event.target.files && event.target.files[0];
  handleFileSelection(file);
});

dropzone.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    fileInput.click();
  }
});

dropzone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropzone.classList.add("dragover");
});

dropzone.addEventListener("dragleave", () => {
  dropzone.classList.remove("dragover");
});

dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("dragover");
  const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
  handleFileSelection(file);
});

uploadBtn.addEventListener("click", async () => {
  if (!selectedFile || isUploading) return;
  clearAlert(alertEl);
  isUploading = true;
  uploadBtn.disabled = true;
  uploadBtn.textContent = "Uploading...";

  try {
    const formData = new FormData();
    formData.append("file", selectedFile);

    const uploaded = await apiRequest("/api/uploads", {
      method: "POST",
      body: formData,
    });

    currentUpload = uploaded;
    uploadedNameEl.textContent = uploaded.original_filename;
    uploadedIdEl.textContent = uploaded.job_id
      ? `${uploaded.upload_id} (Job ID: ${uploaded.job_id})`
      : uploaded.upload_id;
    uploadedSizeEl.textContent = formatBytes(uploaded.size_bytes);
    readyCard.classList.remove("hidden");

    if (uploaded.job_id) {
      // AWS mode: S3 upload automatically triggers Lambda; poll job status without waiting for Start Sync.
      startSyncBtn.disabled = true;
      startSyncBtn.textContent = "Queued (Auto-Sync)";
      renderSyncResult(uploaded);
      showAlert(
        alertEl,
        `Uploaded to S3. Job ${uploaded.job_id} queued for AWS Lambda synchronization...`,
        "info"
      );
      const finishedJob = await pollJobUntilFinished(uploaded.job_id);
      renderSyncResult(finishedJob);
      announceJobOutcome(finishedJob);
    } else {
      startSyncBtn.disabled = false;
      startSyncBtn.textContent = "Start Sync";
      showAlert(alertEl, "CSV uploaded safely. Click Start Sync to run synchronization.", "info");
    }
  } catch (err) {
    showAlert(alertEl, err.message || "Failed to upload CSV file.", "error");
  } finally {
    isUploading = false;
    uploadBtn.disabled = false;
    uploadBtn.textContent = "Upload CSV";
  }
});

startSyncBtn.addEventListener("click", async () => {
  if (!currentUpload || isSyncing) return;
  clearAlert(alertEl);
  isSyncing = true;
  startSyncBtn.disabled = true;
  startSyncBtn.textContent = "Syncing...";

  try {
    let job = await apiRequest("/api/sync-jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ upload_id: currentUpload.upload_id }),
    });

    if (job.status === "queued" || job.status === "processing") {
      renderSyncResult(job);
      showAlert(
        alertEl,
        "Sync job queued for background processing. Waiting for completion...",
        "info"
      );
      job = await pollJobUntilFinished(job.job_id);
    }

    renderSyncResult(job);
    announceJobOutcome(job);
  } catch (err) {
    startSyncBtn.disabled = false;
    startSyncBtn.textContent = "Start Sync";
    showAlert(alertEl, err.message || "Failed to start synchronization.", "error");
  } finally {
    isSyncing = false;
  }
});

function announceJobOutcome(job) {
  if (job.status === "completed") {
    showAlert(alertEl, "Synchronization completed successfully.", "success");
  } else if (job.status === "completed_with_errors") {
    showAlert(
      alertEl,
      "Synchronization completed with row-level errors. Review the job details or error report.",
      "info"
    );
  } else if (job.status === "queued" || job.status === "processing") {
    showAlert(
      alertEl,
      "Sync job is still processing in the background. Open Job Details to check progress.",
      "info"
    );
  } else {
    showAlert(alertEl, job.error_summary || "Synchronization job failed.", "error");
  }
}

async function pollJobUntilFinished(jobId, maxAttempts = 20, intervalMs = 1500) {
  let latest = null;
  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
    latest = await apiRequest(`/api/sync-jobs/${encodeURIComponent(jobId)}`);
    renderSyncResult(latest);
    if (latest.status !== "queued" && latest.status !== "processing") {
      return latest;
    }
  }
  return latest;
}

function renderSyncResult(job) {
  const badgeContainer = document.getElementById("result-status-badge");
  badgeContainer.textContent = "";
  badgeContainer.appendChild(createStatusBadge(job.status));

  const summaryText = document.getElementById("result-summary-text");
  summaryText.textContent = job.error_summary
    ? `Job ${job.job_id}: ${job.error_summary}`
    : `Job ${job.job_id} status: ${job.status} (${job.total_rows ?? 0} row(s)).`;

  document.getElementById("res-total").textContent = String(job.total_rows ?? 0);
  document.getElementById("res-inserted").textContent = String(job.inserted_count ?? 0);
  document.getElementById("res-updated").textContent = String(job.updated_count ?? 0);
  document.getElementById("res-unchanged").textContent = String(job.unchanged_count ?? 0);
  document.getElementById("res-stale").textContent = String(job.stale_count ?? 0);
  document.getElementById("res-invalid").textContent = String(
    (job.invalid_count ?? 0) + (job.failed_count ?? 0)
  );

  document.getElementById("view-job-link").href = `/job?job_id=${encodeURIComponent(job.job_id)}`;
  const errorsLink = document.getElementById("view-errors-link");
  if ((job.invalid_count ?? 0) + (job.failed_count ?? 0) > 0) {
    errorsLink.href = `/errors?job_id=${encodeURIComponent(job.job_id)}`;
    errorsLink.classList.remove("hidden");
  } else {
    errorsLink.classList.add("hidden");
  }

  startSyncBtn.textContent =
    job.status === "queued" || job.status === "processing" ? "Queued..." : "Synced";
  resultCard.classList.remove("hidden");
}
