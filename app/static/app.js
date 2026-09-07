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

function scopedUrl(path) {
  const query = document.body.dataset.runQuery;
  return query ? `${path}?${query}` : path;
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

const EXPAND_STEP = 10;

function wordRanges(code) {
  const ranges = [];
  const walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT);
  let offset = 0;
  let node;
  while ((node = walker.nextNode())) {
    const end = offset + node.data.length;
    if (node.parentElement.closest(".diff-word")) ranges.push([offset, end]);
    offset = end;
  }
  return ranges;
}

function restoreWordRanges(code, ranges) {
  if (ranges.length === 0) return;
  const walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT);
  const nodes = [];
  let node;
  while ((node = walker.nextNode())) nodes.push(node);

  let offset = 0;
  nodes.forEach((textNode) => {
    const start = offset;
    const end = start + textNode.data.length;
    offset = end;
    const cuts = new Set([start, end]);
    ranges.forEach(([rangeStart, rangeEnd]) => {
      if (start < rangeStart && rangeStart < end) cuts.add(rangeStart);
      if (start < rangeEnd && rangeEnd < end) cuts.add(rangeEnd);
    });
    const points = [...cuts].sort((left, right) => left - right);
    if (points.length === 2 && !ranges.some(([rangeStart, rangeEnd]) => rangeStart <= start && start < rangeEnd)) return;

    const fragment = document.createDocumentFragment();
    points.slice(0, -1).forEach((point, index) => {
      const piece = document.createTextNode(textNode.data.slice(point - start, points[index + 1] - start));
      if (ranges.some(([rangeStart, rangeEnd]) => rangeStart <= point && point < rangeEnd)) {
        const mark = document.createElement("span");
        mark.className = "diff-word";
        mark.append(piece);
        fragment.append(mark);
      } else {
        fragment.append(piece);
      }
    });
    textNode.replaceWith(fragment);
  });
}

function highlightDiff(view) {
  if (!window.Prism) return;
  view.querySelectorAll(".diff-code code[data-language]").forEach((code) => {
    const language = code.dataset.language;
    const grammar = window.Prism.languages[language];
    if (!grammar) return;
    const ranges = wordRanges(code);
    const source = code.textContent;
    code.innerHTML = window.Prism.highlight(source, grammar, language);
    restoreWordRanges(code, ranges);
  });
}

function initializeDiff() {
  const view = document.querySelector("[data-diff-view]");
  if (!view) return () => [];

  highlightDiff(view);

  const summary = view.querySelector("#citation-summary");
  const clearButton = view.querySelector("#clear-citations");
  const numbers = [...view.querySelectorAll("button.diff-num:not([disabled])")];
  let activeNumber = numbers.find((button) => !button.closest("tr").hidden);
  if (activeNumber) activeNumber.tabIndex = 0;

  function citedButtons() {
    return numbers.filter((button) => button.getAttribute("aria-pressed") === "true");
  }

  function describeCitations() {
    if (!clearButton) return;
    const count = citedButtons().length;
    clearButton.hidden = count === 0;
    if (count === 0) {
      summary.textContent = "Click a line number to cite it as evidence.";
    } else {
      summary.textContent = `${count} line${count === 1 ? "" : "s"} cited as evidence.`;
    }
  }

  function toggleCitation(button) {
    const pressed = button.getAttribute("aria-pressed") === "true";
    button.setAttribute("aria-pressed", String(!pressed));
    const row = button.closest("tr");
    const anyPressed = [...row.querySelectorAll(".diff-num")].some(
      (candidate) => candidate.getAttribute("aria-pressed") === "true"
    );
    row.classList.toggle("is-cited", anyPressed);
    describeCitations();
  }

  function expandBand(band, direction) {
    const expander = view.querySelector(`.diff-expander-row[data-band="${band}"]`);
    const hidden = [...view.querySelectorAll(`.diff-line-row[data-band="${band}"][hidden]`)];
    if (!expander || hidden.length === 0) return;

    let revealed = hidden;
    if (direction === "up") revealed = hidden.slice(-EXPAND_STEP);
    if (direction === "down") revealed = hidden.slice(0, EXPAND_STEP);
    revealed.forEach((row) => { row.hidden = false; });

    const remaining = hidden.filter((row) => row.hidden);
    if (remaining.length === 0) {
      expander.remove();
      return;
    }
    remaining[0].before(expander);
    expander.querySelector("[data-hidden-count]").textContent = String(remaining.length);
  }

  function makeActive(button) {
    if (!button || button === activeNumber) return;
    if (activeNumber) activeNumber.tabIndex = -1;
    button.tabIndex = 0;
    activeNumber = button;
  }

  function neighbour(button, step) {
    const column = numbers.filter(
      (candidate) => candidate.dataset.side === button.dataset.side && !candidate.closest("tr").hidden
    );
    return column[column.indexOf(button) + step];
  }

  function acrossGutters(button, side) {
    return button.closest("tr").querySelector(`.diff-num[data-side="${side}"]`);
  }

  view.addEventListener("click", (event) => {
    const expander = event.target.closest("[data-expand]");
    if (expander) {
      expandBand(expander.dataset.band, expander.dataset.expand);
      return;
    }
    const number = event.target.closest(".diff-num");
    if (number && !number.disabled) {
      makeActive(number);
      toggleCitation(number);
    }
  });

  view.addEventListener("keydown", (event) => {
    const button = event.target.closest(".diff-num");
    if (!button || event.altKey || event.ctrlKey || event.metaKey) return;
    const moves = {
      ArrowUp: () => neighbour(button, -1),
      ArrowDown: () => neighbour(button, 1),
      ArrowLeft: () => acrossGutters(button, "old"),
      ArrowRight: () => acrossGutters(button, "new"),
    };
    const move = moves[event.key];
    if (!move) return;
    const next = move();
    if (!next || next.disabled) return;
    event.preventDefault();
    makeActive(next);
    next.focus();
  });

  if (clearButton) {
    clearButton.addEventListener("click", () => {
      citedButtons().forEach((button) => button.setAttribute("aria-pressed", "false"));
      view.querySelectorAll(".is-cited").forEach((row) => row.classList.remove("is-cited"));
      describeCitations();
    });
  }

  describeCitations();

  return () =>
    citedButtons().map((button) => ({
      path: button.dataset.path,
      side: button.dataset.side,
      line: Number(button.dataset.line),
    }));
}

function initializeItem(cleanups, citedLines) {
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
      const { response, data } = await jsonRequest(scopedUrl(`/api/items/${slug}/judgments`), {
        method: "POST",
        body: JSON.stringify({
          decision: button.dataset.decision,
          time_to_judgment_ms: Math.round(performance.now() - startedAt),
          opened_contexts: [...openedContexts],
          selected_lines: citedLines(),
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
      const { data } = await jsonRequest(scopedUrl(`/api/judgments/${judgmentId}/reflection`), {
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

function resizeManifestInput(textarea) {
  textarea.style.height = "auto";
  textarea.style.height = `${textarea.scrollHeight}px`;
}

function renderPackageNames(container, names) {
  container.replaceChildren();
  const values = names.length > 0 ? names : ["No package matches yet."];
  values.forEach((name) => {
    const label = document.createElement("span");
    label.textContent = name;
    container.append(label);
  });
}

function initializeManifestSurfaces(cleanups) {
  document.querySelectorAll("[data-manifest-surface]").forEach((surface) => {
    const controller = new AbortController();
    cleanups.push(() => controller.abort());
    const options = { signal: controller.signal };
    const form = surface.querySelector("[data-manifest-form]");
    const status = surface.querySelector("[data-manifest-status]");

    if (form) {
      const textarea = form.querySelector("[data-manifest-input]");
      resizeManifestInput(textarea);
      textarea.addEventListener("input", () => resizeManifestInput(textarea), options);
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const button = form.querySelector("button[type='submit']");
        button.disabled = true;
        setStatus(status, "Reading direct dependencies…");
        try {
          const { data } = await jsonRequest("/api/manifest", {
            method: "POST",
            body: JSON.stringify({ manifest: form.elements.manifest.value }),
          });
          const noun = data.dependency_count === 1 ? "dependency" : "dependencies";
          const verb = data.matched_package_count === 1 ? "has" : "have";
          const result = surface.querySelector("[data-manifest-result]");
          result.querySelector("[data-manifest-summary]").textContent =
            `${data.matched_package_count} of your ${data.dependency_count} direct ${noun} ${verb} items here.`;
          renderPackageNames(
            result.querySelector("[data-matched-packages]"),
            data.matched_packages,
          );
          result.querySelector("[data-stack-run]").href = data.run_url;
          result.hidden = false;
          const current = surface.querySelector("[data-current-manifest]");
          if (current) current.hidden = true;
          form.reset();
          resizeManifestInput(textarea);
          if (surface.dataset.manifestContext === "prompt") form.hidden = true;
          const dismiss = surface.querySelector("[data-manifest-dismiss]");
          if (dismiss) dismiss.hidden = true;
          setStatus(status, "");
        } catch (error) {
          setStatus(status, error.message, true);
        } finally {
          button.disabled = false;
        }
      }, options);
    }

    const dismiss = surface.querySelector("[data-manifest-dismiss]");
    if (dismiss) {
      dismiss.addEventListener("click", async () => {
        dismiss.disabled = true;
        setStatus(status, "Saving this choice…");
        try {
          await jsonRequest("/api/manifest/dismiss", { method: "POST" });
          surface.remove();
        } catch (error) {
          dismiss.disabled = false;
          setStatus(status, error.message, true);
        }
      }, options);
    }

    const clear = surface.querySelector("[data-manifest-clear]");
    if (clear) {
      clear.addEventListener("click", async () => {
        clear.disabled = true;
        clear.textContent = "Clearing…";
        try {
          await jsonRequest("/api/manifest", { method: "DELETE" });
          await navigate("/settings", { historyMode: "replace" });
        } catch (error) {
          clear.disabled = false;
          clear.textContent = "Clear manifest";
          setStatus(status, error.message, true);
        }
      }, options);
    }
  });
}

function initializeScreen() {
  const cleanups = [];
  screenCleanup = () => cleanups.splice(0).forEach((cleanup) => cleanup());
  const screen = document.body.dataset.screen;
  const citedLines = initializeDiff();
  if (screen === "item") initializeItem(cleanups, citedLines);
  if (screen === "reflection") initializeReflection(cleanups);
  if (screen === "reveal" || screen === "clean_reveal") initializeReveal(cleanups);
  initializeManifestSurfaces(cleanups);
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
