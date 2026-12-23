#!/usr/bin/env bash
# Opens a GitHub issue that says what went wrong. If the same alert is already open, it adds a comment instead.
set -euo pipefail
title="Pipeline failed"
if [ "${TEST:-}" = "true" ]; then title="Pipeline failed (planned test)"; fi

checks=$(psql -d plans -X -At -c "SELECT '- ' || check_name || ': ' || problems || ' problem(s)' FROM etl.check_result
  WHERE severity = 'stop' AND NOT passed AND checked_at > now() - interval '1 hour' ORDER BY 1" 2>/dev/null || true)
error=$(grep -E 'ERROR:| ERROR ' "${RUNNER_TEMP:-/tmp}/run.log" 2>/dev/null | tail -n 3 || true)
body="${error:-The run stopped before the pipeline could write to its log.}

Failed checks:
${checks:-- none recorded, so the run stopped before the checks finished}

Full log: $RUN"

open=$(gh issue list -R "$GITHUB_REPOSITORY" --state open --limit 100 --json number,title \
  --jq "[.[] | select(.title == \"$title\")][0].number // empty")
if [ -n "$open" ]; then
  gh issue comment "$open" -R "$GITHUB_REPOSITORY" --body "$body"
else
  gh issue create -R "$GITHUB_REPOSITORY" --title "$title" --body "$body" --assignee "$GITHUB_REPOSITORY_OWNER"
fi
