const targetsEl = document.querySelector("#targets");
const logsEl = document.querySelector("#logs");
const connectionEl = document.querySelector("#connection");
const filterEl = document.querySelector("#host-filter");
let knownHosts = new Set();

function safeText(value) {
  return String(value ?? "");
}

function formatTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleTimeString("de-DE");
}

function renderTargets(targets) {
  document.querySelector("#target-count").textContent = `${targets.length} konfiguriert`;
  targetsEl.replaceChildren();
  for (const target of targets) {
    const card = document.createElement("article");
    card.className = "target";
    const top = document.createElement("div");
    top.className = "target-top";
    const title = document.createElement("h3");
    title.textContent = target.name;
    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = `${target.os} · ${target.hostname}`;
    top.append(title, badge);
    card.append(top);
    const metrics = target.metrics?.data;
    const list = document.createElement("div");
    list.className = "metric-list";
    const instances = metrics?.instances ?? [];
    if (!instances.length) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = "Noch keine Slot-Telemetrie empfangen";
      card.append(empty);
    } else {
      for (const instance of instances) {
        const metric = document.createElement("div");
        metric.className = "metric";
        const name = document.createElement("small");
        name.textContent = safeText(instance.model ?? instance.name ?? "Instanz");
        const state = document.createElement("strong");
        state.textContent = safeText(instance.state ?? (instance.is_processing ? "busy" : "idle"));
        metric.append(name, state);
        const details = [
          instance.slot_id !== null && instance.slot_id !== undefined ? `Slot ${instance.slot_id}` : null,
          instance.prompt_tokens !== null && instance.prompt_tokens !== undefined
            ? `Prompt ${instance.prompt_tokens_processed ?? "?"}/${instance.prompt_tokens}` : null,
          instance.context_tokens ? `Kontext ${instance.context_tokens}` : null,
          instance.cached_tokens ? `Cache ${instance.cached_tokens}` : null,
          instance.prompt_tokens_per_second
            ? `Prefill ${Number(instance.prompt_tokens_per_second).toFixed(1)} tok/s` : null,
          instance.generation_tokens_per_second
            ? `Ausgabe ${Number(instance.generation_tokens_per_second).toFixed(1)} tok/s` : null,
        ].filter(Boolean);
        if (details.length) {
          const detail = document.createElement("small");
          detail.className = "metric-detail";
          detail.textContent = details.join(" · ");
          metric.append(detail);
        }
        list.append(metric);
      }
      card.append(list);
    }
    const updated = document.createElement("p");
    updated.className = "empty";
    updated.textContent = target.metrics?.received_at
      ? `Telemetrie empfangen: ${formatTime(target.metrics.received_at)}`
      : "Warte auf Push-Daten";
    card.append(updated);
    targetsEl.append(card);
    if (target.hostname) knownHosts.add(target.hostname);
  }
  const selected = filterEl.value;
  filterEl.replaceChildren(new Option("Alle Ziele", ""));
  [...knownHosts].sort().forEach(host => filterEl.add(new Option(host, host)));
  filterEl.value = selected;
}

function renderLogs(logs) {
  logsEl.replaceChildren();
  if (!logs.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "Noch keine Logzeilen empfangen.";
    logsEl.append(empty);
    return;
  }
  for (const item of logs) {
    const row = document.createElement("div");
    row.className = "log";
    const time = document.createElement("time");
    time.textContent = formatTime(item.event_time || item.received_at);
    const source = document.createElement("span");
    source.className = "source";
    source.textContent = `${item.hostname}${item.app_name ? ` · ${item.app_name}` : ""}`;
    const message = document.createElement("span");
    message.className = "message";
    message.textContent = item.message;
    row.append(time, source, message);
    logsEl.append(row);
  }
}

async function refresh() {
  try {
    const host = filterEl.value;
    const query = host ? `?hostname=${encodeURIComponent(host)}` : "";
    const [targetsResponse, logsResponse] = await Promise.all([
      fetch("/api/v1/targets", { cache: "no-store" }),
      fetch(`/api/v1/logs${query}`, { cache: "no-store" }),
    ]);
    if (!targetsResponse.ok || !logsResponse.ok) throw new Error("API nicht erreichbar");
    renderTargets(await targetsResponse.json());
    renderLogs(await logsResponse.json());
    connectionEl.className = "connection ok";
    connectionEl.lastChild.textContent = "Verbunden";
  } catch {
    connectionEl.className = "connection error";
    connectionEl.lastChild.textContent = "Verbindung unterbrochen";
  }
}

filterEl.addEventListener("change", refresh);
refresh();
window.setInterval(refresh, 2000);
