let screenCleanup = () => {};
let navigationController = null;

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

function copyBody(nextBody) {
  [...document.body.attributes].forEach((attribute) => document.body.removeAttribute(attribute.name));
  [...nextBody.attributes].forEach((attribute) => document.body.setAttribute(attribute.name, attribute.value));
  document.body.innerHTML = nextBody.innerHTML;
}

async function navigate(url, { historyMode = "push", scrollY = 0 } = {}) {
  if (navigationController) navigationController.abort();
  navigationController = new AbortController();
  const destination = new URL(url, window.location.href);

  try {
    if (historyMode === "push") {
      history.replaceState({ ...(history.state || {}), scrollY: window.scrollY }, "", window.location.href);
    }
    const response = await fetch(destination, {
      headers: { "X-Licode-Navigation": "partial" },
      signal: navigationController.signal,
    });
    if (!response.ok) throw new Error(`Navigation failed (${response.status})`);

    const html = await response.text();
    const nextDocument = new DOMParser().parseFromString(html, "text/html");
    screenCleanup();
    document.title = nextDocument.title;
    copyBody(nextDocument.body);

    const responseUrl = new URL(response.url);
    if (historyMode === "push") {
      history.pushState({ scrollY: 0 }, "", `${responseUrl.pathname}${responseUrl.search}${responseUrl.hash}`);
    } else if (historyMode === "replace") {
      history.replaceState({ scrollY }, "", `${responseUrl.pathname}${responseUrl.search}${responseUrl.hash}`);
    }

    initializeScreen();
    window.scrollTo(0, scrollY);
    const main = document.querySelector("main");
    if (main && scrollY === 0) {
      main.setAttribute("tabindex", "-1");
      main.focus({ preventScroll: true });
      main.removeAttribute("tabindex");
    }
  } catch (error) {
    if (error.name !== "AbortError") window.location.assign(destination);
  }
}

function initializeItem(cleanups) {
  const slug = document.body.dataset.itemSlug;
  const startedAt = performance.now();
  const openedContexts = new Set();
  const timer = document.querySelector("#review-timer");

  if (timer) {
    const interval = window.setInterval(() => {
      const seconds = Math.floor((performance.now() - startedAt) / 1000);
      timer.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    }, 1000);
    cleanups.push(() => window.clearInterval(interval));
  }

  document.querySelectorAll("[data-context-key]").forEach((button) => {
    button.addEventListener("click", () => {
      const card = button.closest(".context-item").querySelector("[data-context-content]");
      const expanded = button.getAttribute("aria-expanded") === "true";
      button.setAttribute("aria-expanded", String(!expanded));
      button.classList.toggle("active", !expanded);
      button.querySelector("span").textContent = expanded ? "+" : "−";
      card.hidden = expanded;
      if (!expanded) openedContexts.add(button.dataset.contextKey);
    });
  });

  const decisionButtons = [...document.querySelectorAll("[data-decision]")];
  const status = document.querySelector("#decision-status");
  async function submitDecision(button) {
    if (!button || button.disabled) return;
    decisionButtons.forEach((candidate) => { candidate.disabled = true; });
    setStatus(status, "Saving your locked judgment…");
    try {
      const { response, data } = await jsonRequest(`/api/items/${slug}/judgments`, {
        method: "POST",
        body: JSON.stringify({
          decision: button.dataset.decision,
          time_to_judgment_ms: Math.round(performance.now() - startedAt),
          opened_contexts: [...openedContexts],
        }),
      });
      await navigate(response.status === 409 ? data.reveal_url : data.next_url);
    } catch (error) {
      decisionButtons.forEach((candidate) => { candidate.disabled = false; });
      setStatus(status, error.message, true);
    }
  }

  decisionButtons.forEach((button) => button.addEventListener("click", () => submitDecision(button)));
  const keyboard = new AbortController();
  document.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.target.matches("input, textarea, select, [contenteditable]")) return;
    const button = decisionButtons[Number(event.key) - 1];
    if (button) {
      event.preventDefault();
      submitDecision(button);
    }
  }, { signal: keyboard.signal });
  cleanups.push(() => keyboard.abort());
}

function initializeReflection(cleanups) {
  const judgmentId = document.body.dataset.judgmentId;
  const form = document.querySelector("#reflection-form");
  const status = document.querySelector("#reflection-status");
  let submitting = false;

  async function continueToReveal(payload) {
    if (submitting) return;
    submitting = true;
    form.querySelectorAll("button").forEach((button) => { button.disabled = true; });
    setStatus(status, "Saving your note…");
    try {
      const { data } = await jsonRequest(`/api/judgments/${judgmentId}/reflection`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      await navigate(data.reveal_url);
    } catch (error) {
      submitting = false;
      form.querySelectorAll("button").forEach((button) => { button.disabled = false; });
      setStatus(status, error.message, true);
    }
  }

  function currentPayload() {
    const selected = form.querySelector("input[name='confidence']:checked");
    return {
      reason: form.elements.reason.value || null,
      confidence: selected ? Number(selected.value) : null,
    };
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    continueToReveal(currentPayload());
  });
  document.querySelector("#skip-reflection").addEventListener("click", () => {
    continueToReveal({ reason: null, confidence: null });
  });

  const keyboard = new AbortController();
  document.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "Escape") {
      event.preventDefault();
      continueToReveal({ reason: null, confidence: null });
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      continueToReveal(currentPayload());
      return;
    }
    if (!event.target.matches("input, textarea, select, [contenteditable]") && ["1", "2", "3"].includes(event.key)) {
      event.preventDefault();
      form.querySelector(`input[name='confidence'][value='${event.key}']`).checked = true;
    }
  }, { signal: keyboard.signal });
  cleanups.push(() => keyboard.abort());
}

function initializeReveal(cleanups) {
  const panel = document.querySelector("[data-stats-url]");
  const summary = document.querySelector("#population-summary");

  async function refreshStats() {
    try {
      const { data } = await jsonRequest(panel.dataset.statsUrl);
      if (!data.enough_responses) {
        const noun = data.response_count === 1 ? "response" : "responses";
        summary.innerHTML = `Early sample: ${data.response_count} ${noun}. <small>Percentages appear at five.</small>`;
      } else {
        summary.innerHTML = `${data.percentages.merge}% said merge. <small>${data.response_count} responses</small>`;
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
  const interval = window.setInterval(refreshStats, 5000);
  cleanups.push(() => window.clearInterval(interval));

  const keyboard = new AbortController();
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.altKey || event.ctrlKey || event.metaKey || event.target.matches("a, button, input, textarea, select")) return;
    event.preventDefault();
    document.querySelector("#next-item").click();
  }, { signal: keyboard.signal });
  cleanups.push(() => keyboard.abort());
}

function initializeRelevance() {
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

function initializeScreen() {
  const cleanups = [];
  screenCleanup = () => cleanups.splice(0).forEach((cleanup) => cleanup());
  const screen = document.body.dataset.screen;
  if (screen === "item") initializeItem(cleanups);
  if (screen === "reflection") initializeReflection(cleanups);
  if (screen === "reveal" || screen === "clean_reveal") initializeReveal(cleanups);
  if (screen === "relevance") initializeRelevance();
}

document.addEventListener("click", (event) => {
  const link = event.target.closest("a[href]");
  if (!link || event.defaultPrevented || event.button !== 0 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  const url = new URL(link.href, window.location.href);
  if (url.origin !== window.location.origin || link.target || link.hasAttribute("download") || (url.pathname === window.location.pathname && url.hash)) return;
  event.preventDefault();
  navigate(url);
});

window.addEventListener("popstate", (event) => {
  navigate(window.location.href, { historyMode: "none", scrollY: event.state?.scrollY || 0 });
});

history.replaceState({ scrollY: window.scrollY }, "", window.location.href);
initializeScreen();
