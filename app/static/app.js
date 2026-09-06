const screen = document.body.dataset.screen;

function setStatus(element, message, isError = false) {
  if (!element) return;
  element.textContent = message;
  element.classList.toggle("error", isError);
}

async function jsonRequest(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await response.json();
  if (!response.ok && response.status !== 409) {
    throw new Error(data.detail || "Request failed");
  }
  return { response, data };
}

if (screen === "item") {
  const slug = document.body.dataset.itemSlug;
  const startedAt = performance.now();
  const openedContexts = new Set();
  const timer = document.querySelector("#review-timer");

  if (timer) {
    window.setInterval(() => {
      const seconds = Math.floor((performance.now() - startedAt) / 1000);
      timer.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    }, 1000);
  }

  const contextPanel = document.querySelector("#context-card");
  document.querySelectorAll("[data-context-key]").forEach((button) => {
    button.addEventListener("click", async () => {
      const key = button.dataset.contextKey;
      try {
        const { data } = await jsonRequest(`/api/items/${slug}/context/${key}`);
        openedContexts.add(key);
        document.querySelectorAll("[data-context-key]").forEach((tab) => tab.classList.remove("active"));
        button.classList.add("active");
        button.querySelector("span").textContent = "−";
        contextPanel.innerHTML = `<span>${data.label}</span><p>${data.content}</p>`;
        contextPanel.hidden = false;
      } catch (error) {
        contextPanel.textContent = error.message;
        contextPanel.hidden = false;
      }
    });
  });

  const decisionButtons = [...document.querySelectorAll("[data-decision]")];
  const status = document.querySelector("#decision-status");
  decisionButtons.forEach((button) => {
    button.addEventListener("click", async () => {
      decisionButtons.forEach((candidate) => { candidate.disabled = true; });
      setStatus(status, "Locking your judgment…");
      try {
        const { response, data } = await jsonRequest(`/api/items/${slug}/judgments`, {
          method: "POST",
          body: JSON.stringify({
            decision: button.dataset.decision,
            time_to_judgment_ms: Math.round(performance.now() - startedAt),
            opened_contexts: [...openedContexts],
          }),
        });
        window.location.assign(response.status === 409 ? data.reveal_url : data.next_url);
      } catch (error) {
        decisionButtons.forEach((candidate) => { candidate.disabled = false; });
        setStatus(status, error.message, true);
      }
    });
  });
}

if (screen === "reflection") {
  const slug = document.body.dataset.itemSlug;
  const judgmentId = document.body.dataset.judgmentId;
  const form = document.querySelector("#reflection-form");
  const status = document.querySelector("#reflection-status");

  async function continueToReveal(payload) {
    form.querySelectorAll("button").forEach((button) => { button.disabled = true; });
    setStatus(status, "Opening the record…");
    try {
      const { data } = await jsonRequest(`/api/judgments/${judgmentId}/reflection`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      window.location.assign(data.reveal_url);
    } catch (error) {
      form.querySelectorAll("button").forEach((button) => { button.disabled = false; });
      setStatus(status, error.message, true);
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const selected = form.querySelector("input[name='confidence']:checked");
    continueToReveal({
      reason: form.elements.reason.value || null,
      confidence: selected ? Number(selected.value) : null,
    });
  });
  document.querySelector("#skip-reflection").addEventListener("click", () => {
    continueToReveal({ reason: null, confidence: null });
  });
}

if (screen === "reveal" || screen === "clean_reveal") {
  const panel = document.querySelector("[data-stats-url]");
  const summary = document.querySelector("#population-summary");
  const clean = document.body.dataset.clean === "true";
  const userDecision = document.body.dataset.userDecision;

  async function refreshStats() {
    try {
      const { data } = await jsonRequest(panel.dataset.statsUrl);
      if (!data.enough_responses) {
        const noun = data.response_count === 1 ? "response" : "responses";
        summary.innerHTML = `${clean ? "This merged and caused no problems. " : ""}Early sample: ${data.response_count} ${noun}. <small>Percentages appear at five.</small>`;
      } else if (clean && userDecision === "request_changes") {
        summary.innerHTML = `This merged and caused no problems. ${data.percentages.request_changes}% of reviewers also flagged it. <small>${data.response_count} responses</small>`;
      } else if (clean) {
        summary.innerHTML = `${data.percentages.merge}% of reviewers approved this clean change. <small>${data.response_count} responses</small>`;
      } else {
        summary.innerHTML = `${data.percentages.merge}% of reviewers approved this. <small>${data.response_count} responses</small>`;
      }

      Object.entries(data.counts).forEach(([decision, count]) => {
        const row = document.querySelector(`[data-distribution='${decision}']`);
        row.querySelector("[data-value]").textContent = data.enough_responses ? `${data.percentages[decision]}%` : count;
        row.querySelector(".bar-track i").style.width = data.enough_responses ? `${data.percentages[decision]}%` : "0%";
      });
    } catch (error) {
      summary.insertAdjacentHTML("beforeend", " <small>Live refresh unavailable.</small>");
    }
  }

  document.querySelector("#refresh-stats").addEventListener("click", refreshStats);
  window.setInterval(refreshStats, 5000);
}

if (screen === "relevance") {
  const form = document.querySelector("#relevance-form");
  const status = document.querySelector("#relevance-status");
  const result = document.querySelector("#relevance-result");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button[type='submit']");
    button.disabled = true;
    setStatus(status, "Reading package names…");
    try {
      const { data } = await jsonRequest("/api/relevance", {
        method: "POST",
        body: JSON.stringify({ manifest: form.elements.manifest.value }),
      });
      document.querySelector("#relevance-summary").textContent = `You import ${data.import_count} packages. ${data.matched_package_count} have items (${data.item_count} changes).`;
      document.querySelector("#matched-packages").innerHTML = data.matched_packages
        .map((name) => `<span>${name}</span>`).join("");
      const item = document.querySelector("#relevant-item");
      if (data.featured_item) {
        document.querySelector("#relevant-introduction").textContent = data.featured_item.introduction;
        document.querySelector("#relevant-title").textContent = data.featured_item.title;
        document.querySelector("#relevant-link").href = `/items/${data.featured_item.slug}`;
        item.hidden = false;
      } else {
        item.hidden = true;
      }
      result.hidden = false;
      setStatus(status, "");
    } catch (error) {
      setStatus(status, error.message, true);
    } finally {
      button.disabled = false;
    }
  });
}
