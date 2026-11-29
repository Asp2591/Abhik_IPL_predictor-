#!/usr/bin/env bash
set -Eeuo pipefail

image="$1"
region="$2"
registry="${image%%/*}"
bundle="$3"
stack_dir=/opt/ipl-predictor
network=ipl-predictor-network
name=ipl-predictor
backup="$name-previous"
env_file=/etc/ipl-predictor/app.env
options=()
if [[ -f "$env_file" ]]; then
  options+=(--env-file "$env_file")
fi

exec 9>/var/lock/ipl-predictor.lock
flock -w 60 9
aws ecr get-login-password --region "$region" | docker login --username AWS --password-stdin "$registry"
docker pull "$image"
install -d -m 755 "$stack_dir"
printf '%s' "$bundle" | base64 -d | tar -xz -C "$stack_dir"
docker compose --project-name ipl-predictor --file "$stack_dir/compose.yml" up -d --no-deps prometheus grafana

exists() {
  docker container inspect "$1" >/dev/null 2>&1
}

# Recover a retained deployment if an earlier run was interrupted.
if exists "$backup"; then
  if exists "$name" && curl -fsS --max-time 3 http://127.0.0.1:8000/health >/dev/null; then
    docker rm -f "$backup"
  else
    if exists "$name"; then docker rm -f "$name"; fi
    docker rename "$backup" "$name"
    docker start "$name"
    docker network connect --alias app "$network" "$name" 2>/dev/null || true
  fi
fi

rollback() {
  local code="$?"
  trap - EXIT
  if (( code != 0 )); then
    docker logs --tail 40 "$name" 2>/dev/null || true
    if exists "$name"; then docker rm -f "$name" || true; fi
    if exists "$backup"; then
      docker rename "$backup" "$name"
      docker start "$name"
      docker network connect --alias app "$network" "$name" 2>/dev/null || true
    fi
  fi
  exit "$code"
}

if exists "$name"; then
  docker rename "$name" "$backup"
fi
trap rollback EXIT
if exists "$backup"; then
  docker stop "$backup"
  docker network disconnect "$network" "$backup" 2>/dev/null || true
fi
docker run -d --name "$name" --restart unless-stopped --network "$network" --network-alias app -p 8000:8000 "${options[@]}" "$image"
for attempt in {1..25}; do
  if curl -fsS --max-time 2 http://127.0.0.1:8000/health &&
     curl -fsS --max-time 2 http://127.0.0.1:8000/metrics >/dev/null; then
    trap - EXIT
    if exists "$backup"; then docker rm "$backup"; fi
    exit 0
  fi
  sleep 2
done
echo "Health check failed. Restoring the previous container if one exists." >&2
exit 1
