import {
  apiRequest,
  clearAlert,
  createStatusBadge,
  createTextCell,
  initShell,
  showAlert,
} from "/js/api.js";

initShell("errors");

const filterForm = document.getElementById("errors-filter-form");
const jobIdInput = document.getElementById("job-id-filter");
const clearFilterBtn = document.getElementById("clear-job-filter");
const loadingEl = document.getElementById("errors-loading");
const emptyEl = document.getElementById("errors-empty");
const tableWrap = document.getElementById("errors-table-wrap");
const tbody = document.getElementById("errors-body");
const pageInfo = document.getElementById("errors-page-info");
const prevBtn = document.getElementById("errors-prev-btn");
const nextBtn = document.getElementById("errors-next-btn");
const alertEl = document.getElementById("errors-alert");

const urlParams = new URLSearchParams(window.location.search);
let currentJobId = (urlParams.get("job_id") || "").trim();
let currentPage = 1;
const pageSize = 50;

if (currentJobId) {
  jobIdInput.value = currentJobId;
  clearFilterBtn.classList.remove("hidden");
}

async function loadErrors() {
  clearAlert(alertEl);
  loadingEl.classList.remove("hidden");
  emptyEl.classList.add("hidden");
  tableWrap.classList.add("hidden");

  try {
    const query = new URLSearchParams({
      job_id: currentJobId,
      page: String(currentPage),
      page_size: String(pageSize),
    });
    const data = await apiRequest(`/api/errors?${query.toString()}`);

    loadingEl.classList.add("hidden");
    const items = Array.isArray(data.items) ? data.items : [];
    if (items.length === 0) {
      emptyEl.classList.remove("hidden");
      return;
    }

    tbody.textContent = "";
    for (const item of items) {
      const tr = document.createElement("tr");

      const fileTd = document.createElement("td");
      const jobLink = document.createElement("a");
      jobLink.href = `/job?job_id=${encodeURIComponent(item.job_id)}`;
      jobLink.textContent = item.original_filename;
      fileTd.appendChild(jobLink);
      tr.appendChild(fileTd);

      tr.appendChild(createTextCell(String(item.row_number)));
      tr.appendChild(createTextCell(item.customer_id, "mono"));

      const catTd = document.createElement("td");
      catTd.appendChild(createStatusBadge(item.outcome));
      tr.appendChild(catTd);

      tr.appendChild(createTextCell(item.reason));
      tr.appendChild(createTextCell(item.row_preview, "mono"));
      tbody.appendChild(tr);
    }

    pageInfo.textContent = `Page ${data.page} of ${data.total_pages} (${data.total} error(s))`;
    prevBtn.disabled = data.page <= 1;
    nextBtn.disabled = data.page >= data.total_pages;
    tableWrap.classList.remove("hidden");
  } catch (err) {
    loadingEl.classList.add("hidden");
    showAlert(alertEl, err.message || "Failed to load error reports.", "error");
  }
}

filterForm.addEventListener("submit", (event) => {
  event.preventDefault();
  currentJobId = jobIdInput.value.trim();
  currentPage = 1;
  clearFilterBtn.classList.toggle("hidden", !currentJobId);
  loadErrors();
});

clearFilterBtn.addEventListener("click", () => {
  jobIdInput.value = "";
  currentJobId = "";
  currentPage = 1;
  clearFilterBtn.classList.add("hidden");
  loadErrors();
});

prevBtn.addEventListener("click", () => {
  if (currentPage > 1) {
    currentPage -= 1;
    loadErrors();
  }
});

nextBtn.addEventListener("click", () => {
  currentPage += 1;
  loadErrors();
});

loadErrors();
