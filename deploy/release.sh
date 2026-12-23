#!/bin/sh
# Deploy the latest main on the server: pull, build, migrate, start, then prove it works.
# From your PC: ssh -i ~/.ssh/rusnipez_oracle deploy@<server> /opt/rusnipez/deploy/release.sh
# Exits non-zero, leaving the failing step on screen, if anything goes wrong.
set -eu

# Everything runs inside main(), so the shell has read the whole script before
# `git pull` replaces this file.
main() {
  cd /opt/rusnipez
  compose="docker compose -f compose.yaml -f compose.prod.yaml"

  echo "== Pull"
  before=$(git rev-parse --short HEAD)
  caddy_before=$(git rev-parse HEAD:deploy/Caddyfile)
  git pull --ff-only
  echo "$before -> $(git rev-parse --short HEAD)"

  echo "== Build"
  $compose build service

  # Before the new code starts, so a failed migration leaves the old version running.
  echo "== Migrate"
  $compose run --rm service rusnipez migrate

  echo "== Start"
  $compose up -d
  # Compose doesn't notice edits inside a mounted file, and git replaced the
  # file the running container still has open.
  if [ "$caddy_before" != "$(git rev-parse HEAD:deploy/Caddyfile)" ]; then
    $compose up -d --force-recreate caddy
  fi
  # Taken after the swap, so a last check by the old container doesn't count.
  started=$(date -u +%s)

  echo "== Check"
  # The first check of Rutgers comes seconds after start; allow for a slow boot and one retry.
  tries=0
  until fresh "$started"; do
    tries=$((tries + 1))
    if [ "$tries" -ge 36 ]; then
      echo "The new version is running, but no healthy API with a new Rutgers check after 3 minutes (is Rutgers down?). Recent logs:" >&2
      $compose logs --tail 40 service >&2
      exit 1
    fi
    sleep 5
  done

  docker image prune -f
  version=$($compose exec -T service python -c 'import rusnipez; print(rusnipez.__version__)')
  echo "Running $version"
}

# True once the API is healthy and has checked Rutgers since the given time.
fresh() {
  curl -fsS --max-time 10 http://127.0.0.1:8000/api/health >/dev/null 2>&1 || return 1
  last=$(curl -fsS --max-time 10 http://127.0.0.1:8000/api/v1/stats 2>/dev/null |
    sed -n 's/.*"lastPollAt":"\([^"]*\)".*/\1/p')
  [ -n "$last" ] && [ "$(date -u -d "$last" +%s)" -ge "$1" ]
}

main "$@"
exit
