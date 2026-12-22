import {
  apiRequest,
  clearAlert,
  createStatusBadge,
  createTextCell,
  formatTimestamp,
  initShell,
  showAlert,
} from "/js/api.js";

initShell("history");

const params = new URLSearchParams(window.location.search);
const jobId = params.get("job_id") || "";

const alertEl = document.getElementById("job-alert");
const summaryCard = document.getElementById("job-summary-card");
const rowsCard = document.getElementById("job-rows-card");
const outcomeFilter = document.getElementById("outcome-filter");
const rowsEmpty = document.getElementById("rows-empty");
const rowsTableWrap = document.getElementById("rows-table-wrap");
const rowsBody = document.getElementById("rows-body");
const pageInfo = document.getElementById("rows-page-info");
const prevBtn = document.getElementById("rows-prev-btn");
const nextBtn = document.getElementById("rows-next-btn");

let currentOutcome = "";
let currentPage = 1;
const pageSize = 50;

function computeDuration(startedAt, completedAt) {
  if (!startedAt || !completedAt) return "—";
  const ms = new Date(completedAt).getTime() - new Date(startedAt).getTime();
  if (Number.isNaN(ms) || ms < 0) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

async function loadJob() {
  clearAlert(alertEl);
  if (!jobId) {
    showAlert(alertEl, "No job_id provided in URL. Open a job from Sync History.", "error");
    return;
  }

  try {
    const job = await apiRequest(`/api/sync-jobs/${encodeURIComponent(jobId)}`);
    document.getElementById("job-filename").textContent = job.original_filename;
    document.getElementById("job-id-text").textContent = job.job_id;

    const badgeWrap = document.getElementById("job-status-badge");
    badgeWrap.textContent = "";
    badgeWrap.appendChild(createStatusBadge(job.status));

    document.getElementById("job-started").textContent = formatTimestamp(job.started_at);
    document.getElementById("job-completed").textContent = formatTimestamp(job.completed_at);
    document.getElementById("job-duration").textContent = computeDuration(
      job.started_at,
      job.completed_at
    );

    const errBanner = document.getElementById("job-error-banner");
    if (job.error_summary) {
      errBanner.textContent = job.error_summary;
      errBanner.classList.remove("hidden");
    } else {
      errBanner.classList.add("hidden");
    }

    document.getElementById("job-total").textContent = String(job.total_rows ?? 0);
    document.getElementById("job-inserted").textContent = String(job.inserted_count ?? 0);
    document.getElementById("job-updated").textContent = String(job.updated_count ?? 0);
    document.getElementById("job-unchanged").textContent = String(job.unchanged_count ?? 0);
    document.getElementById("job-stale").textContent = String(job.stale_count ?? 0);
    document.getElementById("job-errors").textContent = String(
      (job.invalid_count ?? 0) + (job.failed_count ?? 0)
    );

    summaryCard.classList.remove("hidden");
    rowsCard.classList.remove("hidden");
    await loadRows();
  } catch (err) {
    showAlert(alertEl, err.message || "Failed to load sync job.", "error");
  }
}

async function loadRows() {
  rowsEmpty.classList.add("hidden");
  rowsTableWrap.classList.add("hidden");

  try {
    const query = new URLSearchParams({
      outcome: currentOutcome,
      page: String(currentPage),
      page_size: String(pageSize),
    });
    const data = await apiRequest(
      `/api/sync-jobs/${encodeURIComponent(jobId)}/rows?${query.toString()}`
    );

    const items = Array.isArray(data.items) ? data.items : [];
    if (items.length === 0) {
      rowsEmpty.classList.remove("hidden");
      return;
    }

    rowsBody.textContent = "";
    for (const row of items) {
      const tr = document.createElement("tr");
      tr.appendChild(createTextCell(String(row.row_number)));
      tr.appendChild(createTextCell(row.customer_id, "mono"));

      const outcomeTd = document.createElement("td");
      outcomeTd.appendChild(createStatusBadge(row.outcome));
      tr.appendChild(outcomeTd);

      tr.appendChild(createTextCell(row.reason));
      tr.appendChild(createTextCell(row.row_preview, "mono"));
      rowsBody.appendChild(tr);
    }

    pageInfo.textContent = `Page ${data.page} of ${data.total_pages} (${data.total} row(s))`;
    prevBtn.disabled = data.page <= 1;
    nextBtn.disabled = data.page >= data.total_pages;
    rowsTableWrap.classList.remove("hidden");
  } catch (err) {
    showAlert(alertEl, err.message || "Failed to load row outcomes.", "error");
  }
}

outcomeFilter.addEventListener("change", () => {
  currentOutcome = outcomeFilter.value;
  currentPage = 1;
  loadRows();
});

prevBtn.addEventListener("click", () => {
  if (currentPage > 1) {
    currentPage -= 1;
    loadRows();
  }
});

nextBtn.addEventListener("click", () => {
  currentPage += 1;
  loadRows();
});

loadJob();
