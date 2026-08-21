(() => {
  "use strict";

  const root = document.getElementById("kiosk");
  if (!root) return;

  const steps = {
    scan: document.getElementById("scan-step"),
    employee: document.getElementById("employee-step"),
    result: document.getElementById("result-step"),
  };
  const scanForm = document.getElementById("scan-form");
  const employeeForm = document.getElementById("employee-form");
  const barcodeInput = document.getElementById("barcode");
  const employeeInput = document.getElementById("employee-number");
  const pendingDevice = document.getElementById("pending-device");
  const employeeTitle = document.getElementById("employee-title");
  const employeeContext = document.getElementById("employee-context");
  const resultTitle = document.getElementById("result-title");
  const resultMessage = document.getElementById("result-message");
  const resultSymbol = document.getElementById("result-symbol");
  const help = document.getElementById("help");
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const resetDelay = Number(root.dataset.resetDelay) || 2500;
  let state = "scan";
  let activeBarcode = "";
  let employeeAction = "checkout";
  let resetTimer;
  let busy = false;

  function updateMetrics(metrics) {
    if (!metrics) return;
    const total = Math.max(Number(metrics.total) || 0, 1);
    document.querySelectorAll(".kiosk-gauge[data-metric]").forEach((gauge) => {
      const key = gauge.dataset.metric;
      const value = Number(metrics[key]) || 0;
      const progress = gauge.querySelector(".gauge-progress");
      gauge.querySelector(".gauge-value").textContent = String(value);
      progress.setAttribute("stroke-dasharray", `${Math.round(value / total * 1000) / 10} 100`);
      gauge.setAttribute("aria-label", `${gauge.querySelector("figcaption").textContent}: ${value} of ${metrics.total} devices`);
    });
  }

  function showStep(next) {
    state = next;
    Object.entries(steps).forEach(([name, element]) => { element.hidden = name !== next; });
    if (next === "scan") window.setTimeout(() => barcodeInput.focus(), 0);
    if (next === "employee") window.setTimeout(() => employeeInput.focus(), 0);
  }

  function reset() {
    window.clearTimeout(resetTimer);
    busy = false;
    activeBarcode = "";
    employeeAction = "checkout";
    scanForm.reset();
    employeeForm.reset();
    help.hidden = true;
    showStep("scan");
  }

  function result(message, isError = false) {
    busy = false;
    resultTitle.textContent = isError ? "Unable to process" : "Complete";
    resultMessage.textContent = message;
    resultSymbol.textContent = isError ? "!" : "✓";
    steps.result.classList.toggle("error", isError);
    showStep("result");
    resetTimer = window.setTimeout(reset, isError ? Math.max(resetDelay, 4000) : resetDelay);
  }

  async function post(url, body) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify(body),
    });
    if (response.status === 401) {
      window.location.reload();
      throw new Error("Kiosk session expired.");
    }
    let payload;
    try { payload = await response.json(); } catch { payload = { message: "The server returned an unexpected response." }; }
    if (!response.ok) throw new Error(payload.message || "Unable to process the scan.");
    return payload;
  }

  scanForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    activeBarcode = barcodeInput.value.trim();
    if (!activeBarcode) return;
    busy = true;
    try {
      const payload = await post(root.dataset.scanUrl, { barcode: activeBarcode });
      updateMetrics(payload.metrics);
      busy = false;
      if (payload.outcome === "NEEDS_EMPLOYEE" || payload.outcome === "NEEDS_RETURN_EMPLOYEE") {
        employeeAction = payload.outcome === "NEEDS_RETURN_EMPLOYEE" ? "checkin" : "checkout";
        employeeTitle.textContent = employeeAction === "checkin" ? "Scan returning employee" : "Scan employee number";
        employeeContext.textContent = employeeAction === "checkin" ? "Returning" : "Checking out";
        pendingDevice.textContent = payload.barcode;
        showStep("employee");
      } else {
        result(payload.message);
      }
    } catch (error) {
      result(error.message, true);
    }
  });

  employeeForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const employeeNumber = employeeInput.value.trim();
    if (!employeeNumber) return;
    busy = true;
    try {
      const url = employeeAction === "checkin" ? root.dataset.checkinUrl : root.dataset.checkoutUrl;
      const payload = await post(url, { barcode: activeBarcode, employee_number: employeeNumber });
      updateMetrics(payload.metrics);
      result(payload.message);
    } catch (error) {
      result(error.message, true);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      reset();
    } else if (event.key === "F1") {
      event.preventDefault();
      help.hidden = !help.hidden;
      if (help.hidden) showStep(state);
    }
  });

  document.addEventListener("click", () => {
    if (!help.hidden || state === "result") return;
    (state === "employee" ? employeeInput : barcodeInput).focus();
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && state !== "result") showStep(state); });

  const clock = document.getElementById("clock");
  function updateClock() { clock.textContent = new Intl.DateTimeFormat([], { hour: "2-digit", minute: "2-digit" }).format(new Date()); }
  updateClock();
  window.setInterval(updateClock, 30000);
  reset();
})();
