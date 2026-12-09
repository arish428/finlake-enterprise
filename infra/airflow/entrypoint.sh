#!/usr/bin/env bash
# Grant the airflow user access to the Docker socket, then hand off to the
# official entrypoint (which drops root via gosu).
set -euo pipefail

if [ "$(id -u)" = "0" ] && [ -S /var/run/docker.sock ]; then
  sock_gid="$(stat -c '%g' /var/run/docker.sock)"
  if ! getent group "${sock_gid}" >/dev/null 2>&1; then
    groupadd -o -g "${sock_gid}" dockerhost
  fi
  group_name="$(getent group "${sock_gid}" | cut -d: -f1)"
  usermod -aG "${group_name}" airflow
fi

exec /entrypoint "$@"
