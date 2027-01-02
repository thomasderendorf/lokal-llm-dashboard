(() => {
  function modelKey(target, model) {
    return JSON.stringify([String(target?.id ?? ""), String(model ?? "")]);
  }

  function targetHosts(target) {
    return [
      target?.id,
      target?.hostname,
      ...(Array.isArray(target?.aliases) ? target.aliases : []),
    ].filter(value => typeof value === "string" && value)
      .map(value => value.toLowerCase());
  }

  function matchesModelLog(target, model, log) {
    return log?.app_name === `llama-server-${model || "llama.cpp"}`
      && targetHosts(target).includes(String(log.hostname ?? "").toLocaleLowerCase());
  }

  window.LldModelIdentity = { modelKey, targetHosts, matchesModelLog };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = window.LldModelIdentity;
  }
})();
