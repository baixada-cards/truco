# Sourced only during a web-only release. Never use an actual player's session.
open_probe() {
  local origin="$1"
  curl --fail --silent --show-error --max-time 20 \
    --cookie-jar "$RUNNER_TEMP/probe.cookies" \
    --header 'content-type: application/json' \
    --data '{"humanPlayer":0,"startingDealer":1,"botKind":"random","seed":20260724}' \
    --output "$RUNNER_TEMP/probe.json" "$origin/api/game/session" || return 1
  test -s "$RUNNER_TEMP/probe.cookies" || return 1
  check_probe "$origin"
}

check_probe() {
  local origin="$1" id
  id="$(jq -er '.matchId | select(test("^[a-zA-Z0-9_-]+$"))' "$RUNNER_TEMP/probe.json")" || return 1
  curl --fail --silent --show-error --max-time 20 \
    --cookie "$RUNNER_TEMP/probe.cookies" --output "$RUNNER_TEMP/probe-read.json" \
    "$origin/api/game/session/$id" || return 1
  jq -es --slurpfile original "$RUNNER_TEMP/probe.json" '
    def snapshot: {matchId, humanPlayer, state, publicView, playerView, legalActions};
    length == 1 and ($original | length == 1) and (.[0] |
      .humanPlayer == 0 and (.state | type == "object") and
      (.publicView | type == "object") and (.playerView | type == "object") and
      (.legalActions | type == "array") and (snapshot == ($original[0] | snapshot)))
  ' "$RUNNER_TEMP/probe-read.json" >/dev/null
}
