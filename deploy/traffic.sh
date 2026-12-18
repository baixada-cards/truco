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
  local service="$1" image="$2" revision serving
  revision="$(describe_service "$service" |
    jq -er --arg image "$image" '
      if .spec.template.spec.containers[0].image == $image and
         .status.latestReadyRevisionName == .status.latestCreatedRevisionName and
         (.status.latestReadyRevisionName | type == "string" and length > 0)
      then .status.latestReadyRevisionName
      else error("Expected image is not ready") end')"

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
  fi
}
