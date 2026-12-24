/**
 * Shared API client, safe DOM helpers, and navigation shell utilities for SyncFlow.
 */

export async function apiRequest(url, options = {}) {
  const response = await fetch(url, options);
  let payload = null;
  try {
    payload = await response.json();
  } catch (_err) {
    payload = null;
  }

  if (!response.ok) {
    const message =
      payload && payload.error && payload.error.message
        ? payload.error.message
        : `Request failed with status ${response.status}`;
    const err = new Error(message);
    err.status = response.status;
    err.code = payload && payload.error ? payload.error.code : "REQUEST_FAILED";
    throw err;
  }
  return payload;
}

export function initShell(activeNavKey) {
  const menuBtn = document.getElementById("mobile-menu-toggle");
  const sidebar = document.getElementById("sidebar");
  if (menuBtn && sidebar) {
    menuBtn.addEventListener("click", () => {
      const expanded = sidebar.classList.toggle("open");
      menuBtn.setAttribute("aria-expanded", String(expanded));
    });
  }

  document.querySelectorAll("[data-nav]").forEach((link) => {
    if (link.getAttribute("data-nav") === activeNavKey) {
      link.classList.add("active");
      link.setAttribute("aria-current", "page");
    }
  });

  return checkSystemHealth();
}

async function checkSystemHealth() {
  const healthText = document.getElementById("health-status-text");
  const healthDot = document.getElementById("health-status-dot");
  const modeBadge = document.getElementById("mode-badge-text");
  const sidebarFooterDest = document.getElementById("sidebar-destination-label") ||
    document.querySelector(".sidebar-footer div:first-child");
  if (!healthText || !healthDot) return null;

  try {
    const data = await apiRequest("/api/health");
    healthDot.classList.remove("err");
    healthDot.classList.add("ok");
    healthText.textContent = "API Online";
    if (modeBadge && data.mode) {
      modeBadge.textContent = `${data.mode} MODE`;
      modeBadge.classList.toggle("mode-aws", data.mode === "AWS");
    }
    if (sidebarFooterDest && data.mode) {
      sidebarFooterDest.textContent =
        data.mode === "AWS" ? "Destination: Amazon DynamoDB (AWS)" : "Destination: SQLite (Local)";
    }
    return data;
  } catch (_err) {
    healthDot.classList.remove("ok");
    healthDot.classList.add("err");
    healthText.textContent = "API Offline";
    return null;
  }
}

export function showAlert(container, message, type = "error") {
  if (!container) return;
  container.className = `alert alert-${type}`;
  container.textContent = message;
  container.classList.remove("hidden");
}

export function clearAlert(container) {
  if (!container) return;
  container.textContent = "";
  container.classList.add("hidden");
}

export function formatBytes(bytes) {
  if (typeof bytes !== "number" || Number.isNaN(bytes)) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatTimestamp(isoString) {
  if (!isoString) return "—";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return isoString;
  return parsed.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function createStatusBadge(status) {
  const span = document.createElement("span");
  span.className = "badge";
  const map = {
    completed: { cls: "badge-success", label: "Completed" },
    completed_with_errors: { cls: "badge-warning", label: "Completed with Errors" },
    failed: { cls: "badge-error", label: "Failed" },
    processing: { cls: "badge-info", label: "Processing" },
    queued: { cls: "badge-neutral", label: "Queued" },
    inserted: { cls: "badge-success", label: "Inserted" },
    updated: { cls: "badge-info", label: "Updated" },
    unchanged: { cls: "badge-neutral", label: "Unchanged" },
    stale: { cls: "badge-warning", label: "Stale" },
    invalid: { cls: "badge-error", label: "Invalid" },
  };
  const entry = map[status] || { cls: "badge-neutral", label: status || "Unknown" };
  span.classList.add(entry.cls);
  span.textContent = entry.label;
  return span;
}

export function createTextCell(text, extraClass = "") {
  const td = document.createElement("td");
  if (extraClass) td.className = extraClass;
  td.textContent = text === null || text === undefined || text === "" ? "—" : String(text);
  return td;
}
