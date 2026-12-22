import {
  apiRequest,
  clearAlert,
  createStatusBadge,
  createTextCell,
  formatTimestamp,
  initShell,
  showAlert,
} from "/js/api.js";

initShell("overview");

async function loadDashboard() {
  const alertEl = document.getElementById("dashboard-alert");
  const loadingEl = document.getElementById("jobs-loading");
  const emptyEl = document.getElementById("jobs-empty");
  const tableWrap = document.getElementById("jobs-table-wrap");
  const tbody = document.getElementById("recent-jobs-body");

  const latestCard = document.getElementById("latest-sync-card");
  const latestMeta = document.getElementById("latest-sync-meta");
  const latestBadge = document.getElementById("latest-sync-badge");
  const latestLink = document.getElementById("latest-sync-link");

  const recentRecordsEmpty = document.getElementById("recent-records-empty");
  const recentRecordsWrap = document.getElementById("recent-records-wrap");
  const recentRecordsBody = document.getElementById("recent-records-body");

  clearAlert(alertEl);

  try {
    const data = await apiRequest("/api/dashboard/summary");

    document.getElementById("stat-customers").textContent = String(data.total_customers ?? 0);
    document.getElementById("stat-total-jobs").textContent = String(data.total_jobs ?? 0);
    document.getElementById("stat-completed-jobs").textContent = String(data.completed_jobs ?? 0);
    document.getElementById("stat-error-jobs").textContent = String(data.jobs_with_errors ?? 0);
    document.getElementById("stat-rows-summary").textContent =
      `${data.total_inserted ?? 0} inserted · ${data.total_updated ?? 0} updated · ${data.total_invalid ?? 0} invalid`;
    document.getElementById("stat-failed-jobs-sub").textContent =
      `${data.failed_jobs ?? 0} job-level failure(s)`;

    if (data.latest_job) {
      const latest = data.latest_job;
      latestMeta.textContent =
        `${latest.original_filename} · Job ${latest.job_id} · ` +
        `${formatTimestamp(latest.completed_at || latest.started_at || latest.created_at)}`;
      latestBadge.textContent = "";
      latestBadge.appendChild(createStatusBadge(latest.status));
      latestLink.href = `/job?job_id=${encodeURIComponent(latest.job_id)}`;
      latestCard.classList.remove("hidden");
    } else {
      latestCard.classList.add("hidden");
    }

    loadingEl.classList.add("hidden");

    const jobs = Array.isArray(data.recent_jobs) ? data.recent_jobs : [];
    if (jobs.length === 0) {
      emptyEl.classList.remove("hidden");
      tableWrap.classList.add("hidden");
    } else {
      tbody.textContent = "";
      for (const job of jobs) {
        const tr = document.createElement("tr");
        tr.appendChild(createTextCell(job.original_filename));
        tr.appendChild(createTextCell(formatTimestamp(job.started_at || job.created_at)));

        const statusTd = document.createElement("td");
        statusTd.appendChild(createStatusBadge(job.status));
        tr.appendChild(statusTd);

        tr.appendChild(createTextCell(String(job.total_rows ?? 0)));
        tr.appendChild(createTextCell(String(job.inserted_count ?? 0)));
        tr.appendChild(createTextCell(String(job.updated_count ?? 0)));
        tr.appendChild(createTextCell(String(job.invalid_count ?? 0)));

        const actionTd = document.createElement("td");
        const link = document.createElement("a");
        link.href = `/job?job_id=${encodeURIComponent(job.job_id)}`;
        link.textContent = "View details";
        actionTd.appendChild(link);
        tr.appendChild(actionTd);

        tbody.appendChild(tr);
      }

      emptyEl.classList.add("hidden");
      tableWrap.classList.remove("hidden");
    }

    const recentRecords = Array.isArray(data.recent_records) ? data.recent_records : [];
    if (recentRecords.length === 0) {
      recentRecordsEmpty.classList.remove("hidden");
      recentRecordsWrap.classList.add("hidden");
    } else {
      recentRecordsBody.textContent = "";
      for (const rec of recentRecords) {
        const tr = document.createElement("tr");
        tr.appendChild(createTextCell(rec.customer_id, "mono"));
        tr.appendChild(createTextCell(rec.name));
        tr.appendChild(createTextCell(rec.email));
        tr.appendChild(createTextCell(rec.city));
        tr.appendChild(createTextCell(formatTimestamp(rec.synced_at)));
        recentRecordsBody.appendChild(tr);
      }
      recentRecordsEmpty.classList.add("hidden");
      recentRecordsWrap.classList.remove("hidden");
    }
  } catch (err) {
    loadingEl.classList.add("hidden");
    showAlert(alertEl, err.message || "Failed to load dashboard metrics.", "error");
  }
}

loadDashboard();
