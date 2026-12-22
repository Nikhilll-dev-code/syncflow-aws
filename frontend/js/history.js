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

const statusFilter = document.getElementById("status-filter");
const loadingEl = document.getElementById("history-loading");
const emptyEl = document.getElementById("history-empty");
const tableWrap = document.getElementById("history-table-wrap");
const tbody = document.getElementById("history-body");
const pageInfo = document.getElementById("history-page-info");
const prevBtn = document.getElementById("history-prev-btn");
const nextBtn = document.getElementById("history-next-btn");
const alertEl = document.getElementById("history-alert");

let currentStatus = "";
let currentPage = 1;
const pageSize = 20;

async function loadHistory() {
  clearAlert(alertEl);
  loadingEl.classList.remove("hidden");
  emptyEl.classList.add("hidden");
  tableWrap.classList.add("hidden");

  try {
    const params = new URLSearchParams({
      status: currentStatus,
      page: String(currentPage),
      page_size: String(pageSize),
    });
    const data = await apiRequest(`/api/sync-jobs?${params.toString()}`);

    loadingEl.classList.add("hidden");
    const items = Array.isArray(data.items) ? data.items : [];
    if (items.length === 0) {
      emptyEl.classList.remove("hidden");
      return;
    }

    tbody.textContent = "";
    for (const job of items) {
      const tr = document.createElement("tr");
      tr.appendChild(createTextCell(job.original_filename));

      const statusTd = document.createElement("td");
      statusTd.appendChild(createStatusBadge(job.status));
      tr.appendChild(statusTd);

      tr.appendChild(createTextCell(formatTimestamp(job.started_at || job.created_at)));
      tr.appendChild(createTextCell(formatTimestamp(job.completed_at)));
      tr.appendChild(createTextCell(String(job.total_rows ?? 0)));
      tr.appendChild(createTextCell(String(job.inserted_count ?? 0)));
      tr.appendChild(createTextCell(String(job.updated_count ?? 0)));
      tr.appendChild(createTextCell(String(job.unchanged_count ?? 0)));
      tr.appendChild(createTextCell(String(job.stale_count ?? 0)));
      tr.appendChild(createTextCell(String(job.invalid_count ?? 0)));
      tr.appendChild(createTextCell(String(job.failed_count ?? 0)));

      const linkTd = document.createElement("td");
      const link = document.createElement("a");
      link.href = `/job?job_id=${encodeURIComponent(job.job_id)}`;
      link.textContent = "Inspect";
      linkTd.appendChild(link);
      tr.appendChild(linkTd);

      tbody.appendChild(tr);
    }

    pageInfo.textContent = `Page ${data.page} of ${data.total_pages} (${data.total} job(s))`;
    prevBtn.disabled = data.page <= 1;
    nextBtn.disabled = data.page >= data.total_pages;
    tableWrap.classList.remove("hidden");
  } catch (err) {
    loadingEl.classList.add("hidden");
    showAlert(alertEl, err.message || "Failed to load sync history.", "error");
  }
}

statusFilter.addEventListener("change", () => {
  currentStatus = statusFilter.value;
  currentPage = 1;
  loadHistory();
});

prevBtn.addEventListener("click", () => {
  if (currentPage > 1) {
    currentPage -= 1;
    loadHistory();
  }
});

nextBtn.addEventListener("click", () => {
  currentPage += 1;
  loadHistory();
});

loadHistory();
