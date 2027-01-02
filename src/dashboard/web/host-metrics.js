(function attachHostMetrics(root) {
  function view(target) {
    const metric = target.host_metrics;
    const available = metric?.status === "available"
      && Number.isFinite(metric.prompt_cache_disk_bytes)
      && metric.prompt_cache_disk_bytes >= 0;
    return {
      title: target.name || target.hostname || target.id,
      label: "Globale Größe des Disk-Cache-Verzeichnisses",
      value: available
        ? `${Number(metric.prompt_cache_disk_bytes).toLocaleString("de-DE")} Bytes`
        : "Nicht verfügbar",
      observedAt: metric?.observed_at || "",
      available,
    };
  }

  root.LldHostMetrics = { view };
})(typeof window === "undefined" ? globalThis : window);
