const modelsEl = document.querySelector("#models");
const lpcacheModelsEl = document.querySelector("#lpcache-models");
const errorsEl = document.querySelector("#errors");
const logsEl = document.querySelector("#logs");
const connectionEl = document.querySelector("#connection");
const modelFilterEl = document.querySelector("#model-filter");
const filterStatusEl = document.querySelector("#log-filter-status");
const devDataModeWrapEl = document.querySelector("#dev-data-mode-wrap");
const devDataModeEl = document.querySelector("#dev-data-mode");
const lpcacheOriginalLinkEl = document.querySelector("#lpcache-original-link");
const lpcacheNativeFrameEl = document.querySelector("#lpcache-native-frame");
const lpcacheNativeUnavailableEl = document.querySelector("#lpcache-native-unavailable");
let selectedModel = "";
let devModeEnabled = false;
let dataMode = "live";
let knownModels = [];
let currentTargets = [];
let currentLogs = [];

function safeText(value) {
  return String(value ?? "");
}

function formatTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleTimeString("de-DE");
}

function number(value) {
  return Number(value ?? 0).toLocaleString("de-DE");
}

function rate(value) {
  return Number.isFinite(Number(value)) && Number(value) > 0
    ? `${Number(value).toFixed(1)} t/s`
    : "—";
}

function formatEta(seconds) {
  let remaining = Math.max(0, Math.ceil(seconds));
  const hours = Math.floor(remaining / 3600);
  remaining %= 3600;
  const minutes = Math.floor(remaining / 60);
  const secs = remaining % 60;
  return [
    hours > 0 ? `${hours}h` : "",
    minutes > 0 ? `${minutes}m` : "",
    `${secs}s`,
  ].filter(Boolean).join(" ");
}

function messageSeverityLevel(item) {
  const message = safeText(item.message);
  if (hasStructuredError(message)) return 3;
  if (/(?:^|\s)E\s+[a-z0-9_-]+(?:\s+[^:\n]+)?\s*:/i.test(message)) return 3;
  if (/(?:^|\s)W\s+[a-z0-9_-]+(?:\s+[^:\n]+)?\s*:/i.test(message)) return 4;
  const label = message.match(
    /(?:^|\s)(EMERG(?:ENCY)?|PANIC|ALERT|CRIT(?:ICAL)?|ERROR|ERR|FATAL|WARN(?:ING)?|NOTICE|INFO(?:RMATIONAL)?|DEBUG)\s*:/i,
  )?.[1]?.toUpperCase();
  if (!label) return null;
  if (["EMERG", "EMERGENCY", "PANIC"].includes(label)) return 0;
  if (label === "ALERT") return 1;
  if (["CRIT", "CRITICAL"].includes(label)) return 2;
  if (["ERROR", "ERR"].includes(label)) return 3;
  if (label === "FATAL") return 2;
  if (["WARN", "WARNING"].includes(label)) return 4;
  if (label === "NOTICE") return 5;
  if (["INFO", "INFORMATIONAL"].includes(label)) return 6;
  return 7;
}

function severityLevel(item) {
  const numeric = Number(item.severity);
  const hasNumericSeverity = item.severity !== null && item.severity !== undefined
    && String(item.severity).trim() !== ""
    && Number.isInteger(numeric) && numeric >= 0 && numeric <= 7;
  const inferred = messageSeverityLevel(item);
  if (inferred !== null && (!hasNumericSeverity || numeric === 6)) return inferred;
  return hasNumericSeverity ? numeric : inferred;
}

function hasStructuredError(message) {
  const match = /["']error["']\s*:\s*\{/i.exec(message);
  if (!match) return false;
  const start = match.index + match[0].lastIndexOf("{");
  let depth = 0;
  let inString = false;
  let escaped = false;
  for (let index = start; index < message.length; index += 1) {
    const character = message[index];
    if (inString) {
      if (escaped) escaped = false;
      else if (character === "\\") escaped = true;
      else if (character === '"') inString = false;
      continue;
    }
    if (character === '"') inString = true;
    else if (character === "{") depth += 1;
    else if (character === "}") {
      depth -= 1;
      if (depth === 0) {
        try {
          const details = JSON.parse(message.slice(start, index + 1));
          return ["code", "message", "type"].some(key =>
            Object.prototype.hasOwnProperty.call(details, key),
          );
        } catch {
          return false;
        }
      }
    }
  }
  return false;
}

function isErrorOrWarning(item) {
  const hasSyslogError = item.severity !== null && item.severity !== undefined
    && Number.isFinite(Number(item.severity)) && Number(item.severity) <= 3;
  const hasSyslogWarning = item.severity !== null && item.severity !== undefined
    && Number.isFinite(Number(item.severity)) && Number(item.severity) === 4;
  const inferredLevel = messageSeverityLevel(item);
  const message = safeText(item.message);
  return hasSyslogError
    || hasSyslogWarning
    || (inferredLevel !== null && inferredLevel <= 4)
    || /(?:^|\s)E\s+[a-z0-9_-]+(?:\s+[^:\n]+)?\s*:/i.test(message)
    || /(?:^|\s)W\s+[a-z0-9_-]+(?:\s+[^:\n]+)?\s*:/i.test(message)
    || /(?:^|\s)WARN(?:ING)?\s*:/i.test(message)
    || /(?:^|\s)(?:ERROR|ERR|FATAL|CRITICAL)\s*:/i.test(message)
    || hasStructuredError(message);
}

function severityClass(item) {
  const level = severityLevel(item);
  return level === null ? "severity-unknown" : `severity-${level}`;
}

function modelLogSource(model) {
  return `llama-server-${model}`;
}

function sourceModel(appName) {
  const model = knownModels.find(item => item.logSource === appName);
  return model?.model ?? appName ?? "Unbekannte Quelle";
}

function setModelFilter(model) {
  selectedModel = selectedModel === model ? "" : model;
  modelFilterEl.value = selectedModel;
  filterStatusEl.textContent = selectedModel
    ? `Filter: ${knownModels.find(item => item.model === selectedModel)?.model ?? selectedModel}`
    : "Filter: Alle Modelle";
  renderModels(currentTargets);
  refreshLogs();
}

function renderErrors(logs) {
  logs = logs.filter(isErrorOrWarning);
  errorsEl.replaceChildren();
  document.querySelector("#error-count").textContent =
    `${logs.length} ${logs.length === 1 ? "Eintrag" : "Einträge"}`;
  if (!logs.length) {
    const empty = document.createElement("p");
    empty.className = "empty log-empty";
    empty.textContent = selectedModel
      ? `Keine Fehler oder Warnungen für ${selectedModel}.`
      : "Keine Fehler oder Warnungen in den aktuellen Logs.";
    errorsEl.append(empty);
    return;
  }
  for (const item of logs) {
    const row = document.createElement("div");
    row.className = `error-line ${severityClass(item)}`;
    const time = document.createElement("time");
    time.textContent = `[${formatTime(item.event_time || item.received_at)}]`;
    const source = document.createElement("strong");
    source.className = "error-source";
    source.textContent = `${sourceModel(item.app_name)}:`;
    const message = document.createElement("span");
    message.className = "error-message";
    message.textContent = item.message;
    row.append(time, source, message);
    errorsEl.append(row);
  }
}

function runSummaries(logs) {
  const runs = new Map();
  for (const item of logs) {
    const task = safeText(item.message).match(/\btask\s+(\d+)\b/i)?.[1] ?? "latest";
    if (!runs.has(task)) runs.set(task, {});
    const run = runs.get(task);
    const prompt = safeText(item.message).match(
      /prompt eval time\s*=\s*[\d.]+\s*ms\s*\/\s*(\d+)\s*tokens.*?([\d.]+)\s*tokens per second/i,
    );
    const output = safeText(item.message).match(
      /\|\s*eval time\s*=\s*[\d.]+\s*ms\s*\/\s*(\d+)\s*tokens.*?([\d.]+)\s*tokens per second/i,
    );
    if (prompt && !run.prompt) run.prompt = { tokens: Number(prompt[1]), rate: Number(prompt[2]) };
    if (output && !run.output) run.output = { tokens: Number(output[1]), rate: Number(output[2]) };
  }
  return [...runs.values()].find(run => run.prompt || run.output) ?? null;
}

function modelLogs(instance) {
  const source = modelLogSource(instance.model || "llama.cpp");
  return currentLogs.filter(item => item.app_name === source);
}

function modelLpcacheRecords(stats, model) {
  const rows = Array.isArray(stats?.recent) ? stats.recent : [];
  return rows.filter(item =>
    item && [item.model, item.backend].some(value => String(value ?? "") === model),
  );
}

function lpcacheTime(value) {
  const seconds = Number(value);
  return Number.isFinite(seconds)
    ? formatTime(new Date(seconds * 1000).toISOString())
    : formatTime(value);
}

function lpcacheMetric(label, value) {
  const box = document.createElement("div");
  box.className = "lpcache-metric";
  const caption = document.createElement("span");
  caption.textContent = label;
  const amount = document.createElement("strong");
  amount.textContent = value;
  box.append(caption, amount);
  return box;
}

function renderLpcacheAccesses(panel, records) {
  const heading = document.createElement("h4");
  heading.className = "lpcache-access-title";
  heading.textContent = "Letzte Cache-Zugriffe dieses Modells";
  panel.append(heading);

  if (!records.length) {
    const empty = document.createElement("p");
    empty.className = "lpcache-empty";
    empty.textContent = "Keine modellzugeordneten Zugriffe in der LPCache-Antwort.";
    panel.append(empty);
    return;
  }

  const wrap = document.createElement("div");
  wrap.className = "lpcache-table-wrap";
  const table = document.createElement("table");
  table.className = "lpcache-table";
  const caption = document.createElement("caption");
  caption.className = "visually-hidden";
  caption.textContent = "Letzte LPCache-Zugriffe für dieses Modell";
  const head = document.createElement("thead");
  const headerRow = document.createElement("tr");
  for (const label of ["Zeit", "Cache-Schlüssel", "KV-Ergebnis", "Cache-Tokens", "Anfragedauer"]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    headerRow.append(cell);
  }
  head.append(headerRow);
  const body = document.createElement("tbody");
  for (const item of records.slice(0, 8)) {
    const row = document.createElement("tr");
    const key = String(item.key ?? "");
    const result = item.restored === true
      ? "KV wiederhergestellt"
      : item.cache_hit === true
        ? "Ergebnis-Cache"
        : item.restored === false
          ? "Kein KV-Restore"
          : "—";
    const duration = Number(item.duration_secs);
    const values = [
      lpcacheTime(item.ts),
      key ? `…${key.slice(-8)}` : "—",
      result,
      item.cached_tokens == null ? "—" : number(item.cached_tokens),
      Number.isFinite(duration) ? `${(duration * 1000).toFixed(1)} ms` : "—",
    ];
    for (const value of values) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    body.append(row);
  }
  table.append(caption, head, body);
  wrap.append(table);
  panel.append(wrap);
}

function renderLpcacheModels(stats) {
  lpcacheModelsEl.replaceChildren();
  if (!stats) {
    const unavailable = document.createElement("p");
    unavailable.className = "empty";
    unavailable.textContent = "LPCache-Live-Statistik ist in dieser Datenansicht nicht verfügbar.";
    lpcacheModelsEl.append(unavailable);
    return;
  }
  const backendModels = new Set(
    (Array.isArray(stats?.proxy?.backends) ? stats.proxy.backends : [])
      .map(backend => backend?.model_id)
      .filter(value => typeof value === "string" && value),
  );
  if (!stats || !backendModels.size) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "LPCache meldet derzeit keine Backend-Modelle.";
    lpcacheModelsEl.append(empty);
    return;
  }
  const cacheModels = knownModels.filter(model => backendModels.has(model.model));
  if (!cacheModels.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "LPCache meldet derzeit keine Modelle mit Slot-Telemetrie.";
    lpcacheModelsEl.append(empty);
    return;
  }

  for (const model of cacheModels) {
    const records = modelLpcacheRecords(stats, model.model);
    const backend = stats.proxy.backends.find(item => item?.model_id === model.model);
    const cacheEntries = (Array.isArray(stats?.kv_cache) ? stats.kv_cache : [])
      .filter(item => item && [item.model, item.model_id]
        .some(value => String(value ?? "") === model.model));
    const restoreRows = records.filter(item => typeof item.restored === "boolean");
    const restoreRate = restoreRows.length
      ? `${Math.round((restoreRows.filter(item => item.restored).length / restoreRows.length) * 100)} %`
      : "—";
    const cachedTokenRows = records.filter(item =>
      item.cached_tokens !== null && item.cached_tokens !== undefined
      && Number.isFinite(Number(item.cached_tokens)),
    );
    const cachedTokens = cachedTokenRows.length
      ? number(cachedTokenRows.reduce((sum, item) => sum + Number(item.cached_tokens), 0))
      : "—";
    const restoreTimes = records
      .map(item => Number(item.restore_ms))
      .filter(value => Number.isFinite(value) && value >= 0);
    const averageRestore = restoreTimes.length
      ? `${(restoreTimes.reduce((sum, value) => sum + value, 0) / restoreTimes.length).toFixed(1)} ms`
      : "—";

    const card = document.createElement("article");
    card.className = "card lpcache-model-card";
    const heading = document.createElement("div");
    heading.className = "lpcache-heading";
    const title = document.createElement("h3");
    title.className = "model-name";
    title.textContent = model.model || "llama.cpp";
    const status = document.createElement("span");
    const busySlots = Number(backend?.busy_slots);
    const totalSlots = Number(backend?.n_slots);
    const slotNoun = totalSlots === 1 ? "Slot" : "Slots";
    if (backend?.down) {
      status.className = "lpcache-status status-down";
      status.textContent = "Backend nicht erreichbar";
    } else if (backend?.drained) {
      status.className = "lpcache-status status-paused";
      status.textContent = "Backend pausiert";
    } else if (Number.isFinite(busySlots) && busySlots > 0) {
      status.className = "lpcache-status status-running";
      status.textContent = `Anfrage läuft · ${number(busySlots)}/${number(totalSlots)} ${slotNoun} belegt`;
    } else if (Number.isFinite(busySlots)) {
      status.className = "lpcache-status status-ready";
      status.textContent = `Bereit · ${number(busySlots)}/${number(totalSlots)} ${slotNoun} belegt`;
    } else {
      status.className = "lpcache-status";
      status.textContent = "Backend-Status nicht verfügbar";
    }
    heading.append(title, status);

    const metrics = document.createElement("div");
    metrics.className = "lpcache-metrics";
    metrics.append(
      lpcacheMetric("KV-Restore-Quote", restoreRate),
      lpcacheMetric("KV-Cache-RAM", "—"),
      lpcacheMetric("Ø Restore-Zeit", averageRestore),
      lpcacheMetric("Aktive Cache-Blöcke", cacheEntries.length || "—"),
      lpcacheMetric("Cache-Tokens", cachedTokens),
    );
    const note = document.createElement("p");
    note.className = "lpcache-note";
    note.textContent = records.length
      ? "Nur diesem Modell zugeordnete LPCache-Einträge. RAM- und Cache-Block-Werte werden nicht global aufgeteilt."
      : "Die API liefert aktuell keine Zugriffe mit dieser Modell-ID. Globale LPCache-Zähler werden bewusst nicht auf Modelle verteilt.";
    card.append(heading, metrics, note);
    renderLpcacheAccesses(card, records);
    lpcacheModelsEl.append(card);
  }
}

function modelCard(target, instance) {
  const card = document.createElement("article");
  card.className = `card model-card${selectedModel === instance.model ? " selected-filter" : ""}`;
  card.tabIndex = 0;
  card.setAttribute("role", "button");
  card.setAttribute("aria-pressed", String(selectedModel === instance.model));
  card.setAttribute("aria-label", `Live-Logs für ${instance.model} filtern`);
  card.title = "Klicken, um Live-Logs auf dieses Modell zu filtern";
  card.addEventListener("click", () => setModelFilter(instance.model));
  card.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      setModelFilter(instance.model);
    }
  });

  const active = Boolean(instance.is_processing);
  const state = safeText(instance.state ?? (active ? "busy" : "idle")).toUpperCase();
  const context = Number(instance.context_tokens) || 0;
  const processed = Number(instance.prompt_tokens_processed) || 0;
  const generated = Number(instance.generated_tokens) || 0;
  const logs = modelLogs(instance);
  const taskId = instance.task_id === null || instance.task_id === undefined
    ? null : String(instance.task_id);
  const activeProgress = logs.find(item => {
    const message = safeText(item.message);
    return /prompt processing/i.test(message)
      && (!taskId || new RegExp(`\\btask\\s+${taskId}\\b`, "i").test(message));
  });
  const progressMatch = safeText(activeProgress?.message).match(
    /prompt processing,\s*n_tokens\s*=\s*(\d+),\s*progress\s*=\s*([\d.]+),\s*t\s*=\s*[\d.]+\s*s\s*\/\s*([\d.]+)\s*tokens per second/i,
  );
  const processedNow = progressMatch ? Number(progressMatch[1]) : processed;
  const lastRun = runSummaries(logs);
  const promptRate = active
    ? (instance.prompt_tokens_per_second || progressMatch?.[3])
    : (instance.prompt_tokens_per_second || lastRun?.prompt?.rate);
  const outputRate = active
    ? instance.generation_tokens_per_second
    : (instance.generation_tokens_per_second || lastRun?.output?.rate);
  const progressFraction = progressMatch ? Number(progressMatch[2]) : null;
  const prefillActive = active && state === "PREFILL";
  const logProcessedTokens = Number(progressMatch?.[1]);
  const logPromptRate = Number(progressMatch?.[3]);
  const etaSeconds = prefillActive
    && Number.isFinite(logProcessedTokens)
    && Number.isFinite(progressFraction)
    && progressFraction > 0
    && progressFraction <= 1
    && Number.isFinite(logPromptRate)
    && logPromptRate > 0
    ? Math.max(0, logProcessedTokens * (1 - progressFraction) / progressFraction / logPromptRate)
    : null;
  const used = Math.min(context, active
    ? Number(instance.cached_tokens || 0) + processedNow + generated
    : 0);
  const percent = context ? Math.min(100, (used / context) * 100) : 0;
  const cached = Math.min(used, Number(instance.cached_tokens) || 0);
  const cachedPercent = context ? Math.min(100, (cached / context) * 100) : 0;
  const processedPercent = context ? Math.min(100 - cachedPercent, Math.max(0, percent - cachedPercent)) : 0;

  const heading = document.createElement("div");
  heading.className = "model-heading";
  const titleGroup = document.createElement("div");
  const title = document.createElement("h3");
  title.className = "model-name";
  title.textContent = instance.model || "llama.cpp";
  const meta = document.createElement("p");
  meta.className = "model-meta";
  meta.textContent = `${target.name} · Slot ${safeText(instance.slot_id ?? "—")}`;
  titleGroup.append(title, meta);
  const badge = document.createElement("span");
  badge.className = `status-badge ${state}`;
  badge.textContent = state;
  heading.append(titleGroup, badge);
  card.append(heading);

  const metrics = document.createElement("div");
  metrics.className = "model-metrics";
  for (const [label, value, color] of [
    ["Prefill", rate(promptRate), "blue"],
    ["Ausgabe", rate(outputRate), "purple"],
    ["KV-Cache", `${Math.round(percent)}%`, "green"],
  ]) {
    const box = document.createElement("div");
    box.className = "mini-box";
    const caption = document.createElement("span");
    caption.className = "mini-label";
    caption.textContent = label;
    const amount = document.createElement("strong");
    amount.className = `mini-value ${color}`;
    amount.textContent = value;
    box.append(caption, amount);
    metrics.append(box);
  }
  card.append(metrics);

  const contextWrap = document.createElement("div");
  contextWrap.className = "context-wrap";
  const contextLabels = document.createElement("div");
  contextLabels.className = "context-labels";
  const contextName = document.createElement("span");
  contextName.textContent = "KV-Kontext Belegung";
  const contextAmount = document.createElement("span");
  contextAmount.textContent = `${number(used)} / ${number(context)} Tokens`;
  contextLabels.append(contextName, contextAmount);
  const track = document.createElement("div");
  track.className = "progress-track";
  const cacheBar = document.createElement("span");
  cacheBar.className = "bar-cached";
  cacheBar.style.width = `${cachedPercent}%`;
  const processedBar = document.createElement("span");
  processedBar.className = "bar-processed";
  processedBar.style.width = `${processedPercent}%`;
  track.append(cacheBar, processedBar);
  contextWrap.append(contextLabels, track);
  card.append(contextWrap);

  const slotHeading = document.createElement("h4");
  slotHeading.className = "sub-label";
  slotHeading.textContent = "Live Slot Telemetrie";
  card.append(slotHeading);
  if (!active) {
    const idle = document.createElement("div");
    idle.className = `slot-idle${lastRun ? " last-run" : ""}`;
    idle.textContent = lastRun
      ? `Letzter Lauf · Prefill ${number(lastRun.prompt?.tokens ?? 0)} Tokens (${rate(lastRun.prompt?.rate)}) · Ausgabe ${number(lastRun.output?.tokens ?? 0)} Tokens (${rate(lastRun.output?.rate)})`
      : `Slot ${safeText(instance.slot_id ?? "—")} · Keine aktive Anfrage`;
    card.append(idle);
    return card;
  }

  const slot = document.createElement("div");
  slot.className = "slot-box";
  const slotTop = document.createElement("div");
  slotTop.className = "slot-top";
  const slotState = document.createElement("strong");
  slotState.textContent = prefillActive && progressFraction !== null
    ? `Slot ${safeText(instance.slot_id ?? "—")} · PREFILL (${Math.round(progressFraction * 100)}%)`
    : `Slot ${safeText(instance.slot_id ?? "—")} · ${state}`;
  const slotSpeed = document.createElement("span");
  if (etaSeconds !== null && Number.isFinite(etaSeconds)) {
    slotSpeed.textContent = `ETA: ${formatEta(etaSeconds)} (${number(logPromptRate)} t/s)`;
  } else {
    slotSpeed.textContent = rate(
      instance.generation_tokens_per_second || promptRate,
    );
  }
  slotTop.append(slotState, slotSpeed);
  const slotTrack = document.createElement("div");
  slotTrack.className = "progress-track large";
  const slotCache = cacheBar.cloneNode();
  const slotProcessed = processedBar.cloneNode();
  slotTrack.append(slotCache, slotProcessed);
  const breakdown = document.createElement("div");
  breakdown.className = "slot-breakdown";
  const progressLabel = progressMatch
    ? `${number(processedNow)} Prefill-Tokens (${Math.round(Number(progressMatch[2]) * 100)} %) · ${rate(progressMatch[3])}`
    : `${number(processedNow)} Prefill-Tokens`;
  breakdown.textContent =
    `Cache: ${number(cached)} Tokens · ${progressLabel} · Ausgabe: ${number(generated)} Tokens`;
  slot.append(slotTop, slotTrack, breakdown);
  card.append(slot);
  return card;
}

function renderModels(targets, logs = currentLogs, lpcacheStats = null) {
  currentTargets = targets;
  currentLogs = logs;
  modelsEl.replaceChildren();
  knownModels = targets.flatMap(target =>
    (target.metrics?.data?.instances ?? []).map(instance => ({
      ...instance,
      targetName: target.name,
      logSource: modelLogSource(instance.model || "llama.cpp"),
    })).map(instance => ({ target, ...instance })),
  );
  document.querySelector("#no-models").hidden = knownModels.length > 0;

  const options = [new Option("Alle Modelle anzeigen", "")];
  for (const model of knownModels) {
    options.push(new Option(model.model, model.model));
    modelsEl.append(modelCard(model.target, model));
  }
  renderLpcacheModels(lpcacheStats);
  modelFilterEl.replaceChildren(...options);
  modelFilterEl.value = selectedModel;
  filterStatusEl.textContent = selectedModel
    ? `Filter: ${selectedModel}`
    : "Filter: Alle Modelle";
}

async function fetchJson(path) {
  const url = new URL(path, window.location.origin);
  if (devModeEnabled) url.searchParams.set("source", dataMode);
  const response = await fetch(`${url.pathname}${url.search}`, { cache: "no-store" });
  if (!response.ok) throw new Error("API nicht erreichbar");
  return response.json();
}

async function loadLpcacheDashboardLink() {
  if (devModeEnabled && dataMode !== "live") {
    lpcacheOriginalLinkEl.hidden = true;
    lpcacheNativeFrameEl.hidden = true;
    lpcacheNativeUnavailableEl.hidden = true;
    return;
  }
  try {
    const url = new URL("/api/v1/lpcache/dashboard-link", window.location.origin);
    if (devModeEnabled) url.searchParams.set("source", "live");
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) throw new Error("LPCache-Dashboard-Link nicht verfügbar");
    const payload = await response.json();
    if (typeof payload.url !== "string") throw new Error("Ungültige LPCache-Dashboard-URL");
    lpcacheOriginalLinkEl.href = payload.url;
    lpcacheOriginalLinkEl.hidden = false;
    lpcacheNativeFrameEl.src = payload.url;
    lpcacheNativeFrameEl.hidden = false;
    lpcacheNativeUnavailableEl.hidden = true;
  } catch {
    lpcacheNativeUnavailableEl.hidden = false;
  }
}

function activateView(view, focusTab = false) {
  const tabs = [...document.querySelectorAll("[data-view-tab]")];
  for (const tab of tabs) {
    const selected = tab.dataset.viewTab === view;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    document.querySelector(`#${tab.getAttribute("aria-controls")}`).hidden = !selected;
  }
  if (focusTab) tabs.find(tab => tab.dataset.viewTab === view)?.focus();
  if (window.location.hash !== `#${view}`) {
    window.history.replaceState(null, "", `#${view}`);
  }
}

for (const tab of document.querySelectorAll("[data-view-tab]")) {
  tab.addEventListener("click", () => activateView(tab.dataset.viewTab));
  tab.addEventListener("keydown", event => {
    const tabs = [...document.querySelectorAll("[data-view-tab]")];
    const current = tabs.indexOf(tab);
    let next = null;
    if (event.key === "ArrowRight") next = (current + 1) % tabs.length;
    else if (event.key === "ArrowLeft") next = (current + tabs.length - 1) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    if (next !== null) {
      event.preventDefault();
      activateView(tabs[next].dataset.viewTab, true);
    }
  });
}

function renderLogs(logs) {
  logsEl.replaceChildren();
  const visibleLogs = logs.filter(item => String(item.message ?? "").trim().length > 0);
  if (!visibleLogs.length) {
    const empty = document.createElement("p");
    empty.className = "empty log-empty";
    empty.textContent = selectedModel
      ? `Keine Log-Einträge für ${selectedModel}.`
      : "Noch keine Logzeilen empfangen.";
    logsEl.append(empty);
    return;
  }
  for (const item of visibleLogs) {
    const row = document.createElement("div");
    row.className = `log-line ${severityClass(item)}`;
    const time = document.createElement("time");
    time.textContent = formatTime(item.event_time || item.received_at);
    const model = document.createElement("span");
    model.className = "log-model-tag";
    model.textContent = sourceModel(item.app_name);
    const message = document.createElement("span");
    message.className = "log-message";
    message.textContent = item.message;
    row.append(time, model, message);
    logsEl.append(row);
  }
}

function refreshLogs(logs = currentLogs) {
  const modelLogs = selectedModel
    ? logs.filter(item => item.app_name === modelLogSource(selectedModel))
    : logs;
  renderLogs(modelLogs.slice(0, 100));
  renderErrors(modelLogs);
}

async function refresh() {
  try {
    const [targets, logs, lpcacheStats] = await Promise.all([
      fetchJson("/api/v1/targets"),
      fetchJson("/api/v1/logs?limit=500"),
      !devModeEnabled || dataMode === "live"
        ? fetchJson("/api/v1/lpcache/stats").catch(() => null)
        : Promise.resolve(null),
    ]);
    renderModels(targets, logs, lpcacheStats);
    refreshLogs(logs);
    connectionEl.className = "connection ok";
    connectionEl.lastChild.textContent = "Verbunden";
  } catch {
    connectionEl.className = "connection error";
    connectionEl.lastChild.textContent = "Verbindung unterbrochen";
  }
}

modelFilterEl.addEventListener("change", () => {
  selectedModel = modelFilterEl.value;
  refresh();
});

devDataModeEl.addEventListener("change", () => {
  dataMode = devDataModeEl.value;
  try {
    window.localStorage.setItem("lld-dev-data-mode", dataMode);
  } catch {
    // Der Modus bleibt fuer diese Sitzung auch ohne lokalen Speicher nutzbar.
  }
  selectedModel = "";
  loadLpcacheDashboardLink();
  refresh();
});

async function start() {
  try {
    const devConfig = await fetchJson("/api/v1/dev-mode");
    devModeEnabled = devConfig.enabled === true;
    if (devModeEnabled) {
      try {
        const savedMode = window.localStorage.getItem("lld-dev-data-mode");
        if (savedMode === "live" || savedMode === "static") dataMode = savedMode;
      } catch {
        // Ohne lokalen Speicher gilt der voreingestellte Live-Modus.
        dataMode = "live";
      }
      devDataModeEl.value = dataMode;
      devDataModeWrapEl.hidden = false;
    }
  } catch {
    // Normale Dashboard-Instanzen haben keinen Dev-Modus-Endpunkt.
  }
  const initialView = ["#lpcache", "#lpcache-native"].includes(window.location.hash)
    ? window.location.hash.slice(1)
    : "overview";
  activateView(initialView);
  await loadLpcacheDashboardLink();
  refresh();
  window.setInterval(refresh, 2000);
}

start();
