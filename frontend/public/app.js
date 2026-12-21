// Green "Live" badge, or red with what is wrong.
function showStatus(text, ok) {
  const status = document.getElementById("status");
  const color = ok ? "success" : "error";
  status.className = `badge badge-soft badge-${color}`;
  status.innerHTML = `<span class="status status-${color}"></span>${escapeHtml(text)}`;
}

// Ask the backend if it's up and can reach the database.
async function checkHealth() {
  const status = document.getElementById("status");

  try {
    // Give up after 5 s, so a dead backend shows up quickly.
    const res = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(5000) });
    const data = await res.json();
    showStatus(res.ok ? "Live" : `Database: ${data.database}`, res.ok);
  } catch {
    // Timeout or no JSON at all: nginx couldn't reach the backend.
    showStatus("Backend unreachable", false);
  }

  status.title = `Last check: ${new Date().toLocaleTimeString()}`;
}

checkHealth();
setInterval(checkHealth, 10000);
