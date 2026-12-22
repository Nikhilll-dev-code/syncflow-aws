import {
  apiRequest,
  clearAlert,
  createTextCell,
  formatTimestamp,
  initShell,
  showAlert,
} from "/js/api.js";

initShell("records");

const searchForm = document.getElementById("records-search-form");
const searchInput = document.getElementById("records-search-input");
const clearBtn = document.getElementById("clear-search-btn");
const loadingEl = document.getElementById("records-loading");
const emptyEl = document.getElementById("records-empty");
const emptyTitle = document.getElementById("records-empty-title");
const emptyBody = document.getElementById("records-empty-body");
const tableWrap = document.getElementById("records-table-wrap");
const tbody = document.getElementById("records-body");
const pageInfo = document.getElementById("records-page-info");
const prevBtn = document.getElementById("prev-page-btn");
const nextBtn = document.getElementById("next-page-btn");
const alertEl = document.getElementById("records-alert");

let currentQuery = "";
let currentPage = 1;
const pageSize = 20;

async function loadRecords() {
  clearAlert(alertEl);
  loadingEl.classList.remove("hidden");
  emptyEl.classList.add("hidden");
  tableWrap.classList.add("hidden");

  try {
    const params = new URLSearchParams({
      q: currentQuery,
      page: String(currentPage),
      page_size: String(pageSize),
    });
    const data = await apiRequest(`/api/records?${params.toString()}`);

    loadingEl.classList.add("hidden");
    const items = Array.isArray(data.items) ? data.items : [];

    if (items.length === 0) {
      if (currentQuery) {
        emptyTitle.textContent = "No matching records found";
        emptyBody.textContent = `No customer records matched "${currentQuery}".`;
      } else {
        emptyTitle.textContent = "No destination records yet";
        emptyBody.textContent = "Upload and sync a CSV file to populate customer records.";
      }
      emptyEl.classList.remove("hidden");
      return;
    }

    tbody.textContent = "";
    for (const rec of items) {
      const tr = document.createElement("tr");
      tr.appendChild(createTextCell(rec.customer_id, "mono"));
      tr.appendChild(createTextCell(rec.name));
      tr.appendChild(createTextCell(rec.email));
      tr.appendChild(createTextCell(rec.phone));
      tr.appendChild(createTextCell(rec.city));
      tr.appendChild(createTextCell(formatTimestamp(rec.source_updated_at)));
      tr.appendChild(createTextCell(formatTimestamp(rec.synced_at)));
      tbody.appendChild(tr);
    }

    pageInfo.textContent = `Page ${data.page} of ${data.total_pages} (${data.total} record(s))`;
    prevBtn.disabled = data.page <= 1;
    nextBtn.disabled = data.page >= data.total_pages;
    tableWrap.classList.remove("hidden");
  } catch (err) {
    loadingEl.classList.add("hidden");
    showAlert(alertEl, err.message || "Failed to load customer records.", "error");
  }
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  currentQuery = searchInput.value.trim();
  currentPage = 1;
  clearBtn.classList.toggle("hidden", !currentQuery);
  loadRecords();
});

clearBtn.addEventListener("click", () => {
  searchInput.value = "";
  currentQuery = "";
  currentPage = 1;
  clearBtn.classList.add("hidden");
  loadRecords();
});

prevBtn.addEventListener("click", () => {
  if (currentPage > 1) {
    currentPage -= 1;
    loadRecords();
  }
});

nextBtn.addEventListener("click", () => {
  currentPage += 1;
  loadRecords();
});

loadRecords();
