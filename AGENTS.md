# lokal-llm-dashboard — project instructions

Follow the global OpenCode working rules for language, collaboration, quality,
commit approval and feature-set delivery. Before every commit, obtain explicit
confirmation from Thomas.

- This is an independent project. Never commit site-specific IPs, hosts,
  credentials, certificates or local data.
- Develop and preview in the dashboard checkout on Software-Lab. Keep the
  productive instance untouched until the agreed rollout. Keep live previews
  open in the existing graphical Chromium for joint review.
- Start development with `PYTHONPATH=src python -m dashboard.dev`.
  Live is the default data mode; static is selected via the local switch.
  Use only read-only dashboard GET endpoints (targets/metrics/logs) through
  the local proxy and LPCache GET `/dashboard/api/stats`. LPCache base URL
  belongs only in ignored `.dev.env`. Do not issue write/chat API calls from
  data previews; do not copy databases or enable LLD_DEV_MODE on 901.
- Limited LLM test calls for development/functional tests are permitted
  within scope, without private or productive user data. No production
  load/comparison testing.
- Preserve raw log lines unchanged. Never collect chat API responses or
  model replies centrally; senders must avoid chat content in their logs.
- For relevant changes run parser, API, configuration and storage tests
  (`PYTHONPATH=src python -m unittest discover -s tests -v`) and actual
  integration tests. UI changes require desktop/iPhone Playwright checks.
- Justify new dependencies and declare them in pyproject.toml.
- Production rollout on 901 only after the agreed plan, tests, reviewer and
  feature-set approval; coordinate via Lead and the infrastructure repository.
  Explicit commit approval remains required.
- Local task state and mockups live under .opencode/work/; keep them out of Git
  and remove after acceptance.
