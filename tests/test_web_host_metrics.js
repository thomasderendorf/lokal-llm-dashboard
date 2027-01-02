const assert = require("node:assert/strict");

global.window = global;
require("../src/dashboard/web/host-metrics.js");

const available = window.LldHostMetrics.view({
  id: "target-a",
  name: "Server A",
  host_metrics: {
    prompt_cache_disk_bytes: 2048,
    observed_at: "2027-01-01T12:00:00Z",
    status: "available",
  },
  models: [{ name: "Model A" }],
});
assert.equal(available.title, "Server A");
assert.equal(available.label, "Globale Größe des Disk-Cache-Verzeichnisses");
assert.equal(available.value, "2.048 Bytes");
assert.equal(available.available, true);
assert.equal(available.observedAt, "2027-01-01T12:00:00Z");

for (const host_metrics of [
  null,
  { prompt_cache_disk_bytes: null, status: "unavailable" },
  { prompt_cache_disk_bytes: 2048, status: "error" },
  { prompt_cache_disk_bytes: -1, status: "available" },
]) {
  const result = window.LldHostMetrics.view({ id: "target-b", host_metrics });
  assert.equal(result.value, "Nicht verfügbar");
  assert.equal(result.available, false);
}
