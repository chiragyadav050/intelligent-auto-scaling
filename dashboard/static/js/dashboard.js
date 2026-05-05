/* Dashboard chart wiring. Pulls data from the JSON API and renders a single
 * trend chart on the Overview page. Defensive about missing canvas / Chart.
 */
(function () {
  "use strict";

  const ts = document.getElementById("last-updated");
  if (ts) ts.textContent = new Date().toLocaleString();

  /* ===== Queue status poller ============================================
     Polls /dashboard/api/health every 4s. While a run is in flight,
     disables the Run-now button and shows live elapsed time. When the run
     finishes, refreshes the page so the new run appears.
     ==================================================================== */
  const triggerBtn = document.getElementById("trigger-run-btn");
  const triggerStatus = document.getElementById("trigger-status");
  if (triggerBtn && triggerStatus) {
    let wasInFlight = false;
    let lastSeenRunId = null;

    const fmtElapsed = (ms) => {
      const s = Math.floor(ms / 1000);
      if (s < 60) return s + "s";
      const m = Math.floor(s / 60);
      return m + "m" + String(s % 60).padStart(2, "0") + "s";
    };

    const poll = () => {
      fetch("/dashboard/api/health")
        .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
        .then((data) => {
          const q = data.queue || {};
          const inFlight = !!q.in_flight;

          if (lastSeenRunId === null) lastSeenRunId = data.latest_run_id;

          if (inFlight) {
            const startedAt = q.started_at ? new Date(q.started_at).getTime() : Date.now();
            const elapsed = Date.now() - startedAt;
            triggerBtn.disabled = true;
            triggerBtn.dataset.busy = "true";
            triggerStatus.textContent =
              "Running (" + (q.in_flight_trigger || "—") + ") · " + fmtElapsed(elapsed);
          } else {
            triggerBtn.disabled = false;
            triggerBtn.dataset.busy = "false";
            const last = q.last_status ? "Last run: " + q.last_status : "No runs yet";
            triggerStatus.textContent = last + " · backlog " + (q.backlog || 0);
          }

          if (wasInFlight && !inFlight) {
            // Reload to surface the just-finished run.
            window.setTimeout(() => window.location.reload(), 800);
          }
          if (!wasInFlight && data.latest_run_id && data.latest_run_id !== lastSeenRunId) {
            lastSeenRunId = data.latest_run_id;
          }
          wasInFlight = inFlight;
        })
        .catch(() => {
          triggerStatus.textContent = "queue status unavailable";
        });
    };

    poll();
    window.setInterval(poll, 4000);
  }

  const canvas = document.getElementById("trend-chart");
  if (!canvas || typeof Chart === "undefined") return;

  const styles = getComputedStyle(document.documentElement);
  const colorAccent = styles.getPropertyValue("--color-accent").trim() || "#f5b14e";
  const colorGood   = styles.getPropertyValue("--color-good").trim()   || "#5dd29c";
  const colorMute   = styles.getPropertyValue("--color-text-mute").trim() || "#9aa0a8";
  const colorEdge   = styles.getPropertyValue("--color-edge").trim()   || "#2a2f3a";

  fetch("/dashboard/api/runs")
    .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
    .then((data) => {
      const runs = (data.runs || []).slice().reverse();
      const labels = runs.map((r) => "#" + r.id);
      const passRate = runs.map((r) =>
        r.total ? Math.round((r.passed / r.total) * 1000) / 10 : 0
      );
      const coverage = runs.map((r) => r.coverage_pct ?? null);

      new Chart(canvas, {
        type: "line",
        data: {
          labels,
          datasets: [
            {
              label: "Pass rate (%)",
              data: passRate,
              borderColor: colorGood,
              backgroundColor: colorGood + "33",
              tension: 0.35,
              fill: true,
              pointRadius: 3,
              pointHoverRadius: 5,
            },
            {
              label: "Coverage (%)",
              data: coverage,
              borderColor: colorAccent,
              backgroundColor: "transparent",
              borderDash: [4, 4],
              tension: 0.35,
              pointRadius: 2,
              pointHoverRadius: 5,
              spanGaps: true,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: {
              labels: { color: colorMute, boxWidth: 14, font: { family: "Space Grotesk" } },
            },
            tooltip: {
              backgroundColor: "rgba(0,0,0,0.85)",
              borderColor: colorEdge,
              borderWidth: 1,
              titleFont: { family: "Space Grotesk" },
              bodyFont:  { family: "JetBrains Mono", size: 11 },
              padding: 10,
            },
          },
          scales: {
            x: {
              grid: { color: colorEdge },
              ticks: { color: colorMute, font: { family: "JetBrains Mono", size: 10 } },
            },
            y: {
              suggestedMin: 0,
              suggestedMax: 100,
              grid: { color: colorEdge },
              ticks: {
                color: colorMute,
                font: { family: "JetBrains Mono", size: 10 },
                callback: (v) => v + "%",
              },
            },
          },
        },
      });
    })
    .catch((err) => {
      console.warn("Failed to load run history", err);
    });
})();
