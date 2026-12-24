#!/usr/bin/env bash
# The test step of action.yml. Settings come in as environment variables.
set -uo pipefail

reports="$(mktemp -d "${RUNNER_TEMP:-/tmp}/autopromptix.XXXXXX")"
arguments=()
while IFS= read -r target; do
  target="${target#"${target%%[![:space:]]*}"}"
  target="${target%"${target##*[![:space:]]}"}"
  [[ -n "$target" ]] && arguments+=("$target")
done <<< "$TARGETS"

[[ -n "${FUNCTION:-}" ]] && arguments+=("--function=$FUNCTION")
[[ -n "${FAIL_UNDER:-}" ]] && arguments+=("--fail-under=$FAIL_UNDER")
[[ -n "${CONCURRENCY:-}" ]] && arguments+=("--concurrency=$CONCURRENCY")
[[ -n "${MAX_TOKENS:-}" ]] && arguments+=("--max-tokens=$MAX_TOKENS")
[[ -n "${MAX_COST:-}" ]] && arguments+=("--max-cost=$MAX_COST")
[[ "${IMPROVE:-}" == "true" ]] && arguments+=("--improve")
for ending in html xml json md; do
  arguments+=("--report=$reports/report.$ending")
done

code=0
python -m autopromptix test "${arguments[@]}" || code=$?

if [[ -f "$reports/report.md" ]]; then
  cat "$reports/report.md" >> "$GITHUB_STEP_SUMMARY"
  # For the output below. Without a report there is nothing to upload.
  echo "report-directory=$reports" >> "$GITHUB_OUTPUT"
fi
echo "passed=$([[ $code == 0 ]] && echo true || echo false)" >> "$GITHUB_OUTPUT"
exit "$code"
