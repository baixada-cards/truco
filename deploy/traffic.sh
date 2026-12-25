# Sourced by the production step with errexit and pipefail enabled.
# Distinguish first deployment from a failed read of an existing service.
list_services() {
  gcloud run services list --project "$GCP_PROJECT_ID" --region "$GCP_REGION" \
    --format='json(metadata.name)' |
    jq -cer 'if type == "array" and all(.[]; .metadata.name | type == "string")
             then map(.metadata.name) else error("Invalid service list") end'
}

describe_service() {
  gcloud run services describe "$1" --project "$GCP_PROJECT_ID" \
    --region "$GCP_REGION" --format=json
}

serving_revision() {
  describe_service "$1" |
    jq -er '[.status.traffic[] | select(.percent > 0)] |
      if length == 1 and .[0].percent == 100 and
         (.[0].revisionName | type == "string" and length > 0)
      then .[0].revisionName else error("Expected one revision serving 100%") end'
}

previous_revision() {
  if [[ "$(jq --arg service "$1" 'index($service)' <<< "$2")" == null ]]; then
    return 0
  fi
  serving_revision "$1"
}

promote_revision() {
  local service="$1" image="$2" revision serving attempt ready
  # With pinned traffic, latestReadyRevisionName may still name the old
  # serving revision. Check the new revision itself before moving traffic.
  revision="$(describe_service "$service" |
    jq -er '.status.latestCreatedRevisionName | select(type == "string" and length > 0)')"
  if [[ -n "${3:-}" && "$revision" != "$3" ]]; then
    echo "::error::Candidate changed before promotion of $service" >&2
    return 1
  fi
  for attempt in {1..20}; do
    ready="$(gcloud run revisions describe "$revision" --project "$GCP_PROJECT_ID" \
      --region "$GCP_REGION" --format=json |
      jq -er --arg image "$image" --arg service "$service" --arg revision "$revision" --arg server "$SERVER_SERVICE" '
        if .metadata.name != $revision or
           .metadata.labels["serving.knative.dev/service"] != $service or
           .spec.containers[0].image != $image
        then error("Unexpected revision, service or image")
        elif $service == $server and
          ([.spec.containers[0].env[]? | select(.name == "TRUCO_CHECKPOINT_KEY")] !=
           [{name:"TRUCO_CHECKPOINT_KEY", valueFrom:{secretKeyRef:{name:"truco-checkpoint-key", key:"1"}}}])
        then error("Unexpected checkpoint secret reference")
        else ([.status.conditions[]? | select(.type == "Ready") | .status][0] // "Unknown")
        end')"
    if [[ "$ready" == True ]]; then break; fi
    if [[ "$ready" != Unknown || "$attempt" == 20 ]]; then
      echo "::error::Candidate revision is not ready for $service" >&2
      return 1
    fi
    sleep 3
  done

  # A rollback pins traffic to a named revision across future deployments.
  gcloud run services update-traffic "$service" --project "$GCP_PROJECT_ID" \
    --region "$GCP_REGION" --to-revisions="${revision}=100" --quiet
  serving="$(serving_revision "$service")"
  if [[ "$serving" != "$revision" ]]; then
    echo "::error::Unexpected serving revision for $service" >&2
    return 1
  fi
  echo "$service is serving $revision"
}

restore_revision() {
  local service="$1" revision="$2" serving
  if [[ -z "$revision" ]]; then
    echo "::warning::No previous revision to restore for $service" >&2
    return 0
  fi
  if ! gcloud run services update-traffic "$service" --project "$GCP_PROJECT_ID" \
    --region "$GCP_REGION" --to-revisions="$revision=100" --quiet ||
    ! serving="$(serving_revision "$service")" || [[ "$serving" != "$revision" ]]; then
    echo "::error::Failed to restore $service to $revision" >&2
    return 1
  fi
}
