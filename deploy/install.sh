#!/usr/bin/env bash
if [ -z "${BASH_VERSION:-}" ]; then
    exec bash "$0" "$@"
fi
set -euo pipefail

app_archive="${2:-}"
if (( $# > 2 )) || { (( $# > 0 )) && [[ "$1" != app ]]; }; then
    echo "Usage: sh install.sh [app [rgone-app-ARCH.tar.gz]]" >&2
    exit 2
fi
if [[ -n "$app_archive" && "$app_archive" != /* ]]; then
    app_archive="$PWD/$app_archive"
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
cd -P -- .

docker info --format '{{.ServerVersion}}' >/dev/null
compose=(docker compose)
if ! "${compose[@]}" version >/dev/null 2>&1; then
    compose=(docker-compose)
    "${compose[@]}" version >/dev/null
fi

read_env_var() {
    local key="$1"
    awk -v k="$key" '
        /^[[:space:]]*(#|$)/ { next }
        {
            line = $0
            sub(/\r$/, "", line)
            sub(/^[[:space:]]*(export[[:space:]]+)?/, "", line)
            idx = index(line, "=")
            if (idx == 0) next
            name = substr(line, 1, idx - 1)
            gsub(/[[:space:]]+$/, "", name)
            if (name != k) next
            val = substr(line, idx + 1)
            gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
            if ((val ~ /^".*"$/) || (val ~ /^\047.*\047$/)) {
                val = substr(val, 2, length(val) - 2)
            } else {
                sub(/[[:space:]]+#.*/, "", val)
                gsub(/[[:space:]]+$/, "", val)
            }
            found = val
        }
        END { printf "%s", found }
    ' .env
}

render_nginx_conf() {
    local upstream proxy_secret onechat_server_name
    upstream="$(read_env_var CAPABILITY_HUB_UPSTREAM)"
    upstream="${upstream:-hub-core:8080}"
    proxy_secret="$(read_env_var INTERNAL_PROXY_SECRET)"
    onechat_server_name="$(read_env_var ONECHAT_SERVER_NAME)"
    onechat_server_name="${onechat_server_name:-chat.rg}"
    if [[ -z "$proxy_secret" ]]; then
        echo "WARNING: INTERNAL_PROXY_SECRET is empty in .env. Internal proxy port 8089 will deny all requests (403) until configured." >&2
    fi
    export CAPABILITY_HUB_UPSTREAM="$upstream"
    export INTERNAL_PROXY_SECRET="$proxy_secret"
    export ONECHAT_SERVER_NAME="$onechat_server_name"
    if ! command -v envsubst >/dev/null 2>&1; then
        echo "envsubst is required to render nginx.conf from nginx.conf.template." >&2
        exit 1
    fi
    envsubst '${CAPABILITY_HUB_UPSTREAM} ${INTERNAL_PROXY_SECRET} ${ONECHAT_SERVER_NAME}' < nginx.conf.template > nginx.conf
    chmod 600 nginx.conf || true
}

upgrade_compose_and_nginx_if_legacy() {
    local src_dir="$1"
    local stamp="$2"
    local backup_compose backup_nginx
    COMPOSE_UPGRADED=0
    NGINX_UPGRADED=0

    if [[ ! -e compose.yaml ]]; then
        cp -- "$src_dir/compose.yaml" compose.yaml
        COMPOSE_UPGRADED=1
    elif ! grep -q 'verdaccio:' compose.yaml || ! grep -q 'rgone-shared-net' compose.yaml || ! grep -q 'INTERNAL_PROXY_SECRET' compose.yaml || ! grep -q 'ONECHAT_PUBLIC_URL' compose.yaml; then
        backup_compose="compose.yaml.bak.${stamp}"
        while [[ -e "$backup_compose" ]]; do
            backup_compose="compose.yaml.bak.${stamp}.$$"
        done
        cp -p -- compose.yaml "$backup_compose"
        cp -- "$src_dir/compose.yaml" compose.yaml
        COMPOSE_UPGRADED=1
        printf '==> [UPGRADE] Backed up legacy compose.yaml -> %s (replaced with new version)\n' "$backup_compose"
    fi

    if [[ ! -e nginx.conf.template ]]; then
        if [[ -e nginx.conf ]] && { ! grep -q '/npm/' nginx.conf || ! grep -q '/mcp' nginx.conf; }; then
            backup_nginx="nginx.conf.bak.${stamp}"
            while [[ -e "$backup_nginx" ]]; do
                backup_nginx="nginx.conf.bak.${stamp}.$$"
            done
            cp -p -- nginx.conf "$backup_nginx"
            printf '==> [UPGRADE] Backed up legacy nginx.conf -> %s (replaced with template)\n' "$backup_nginx"
        fi
        cp -- "$src_dir/nginx.conf.template" nginx.conf.template
        NGINX_UPGRADED=1
    elif ! grep -q 'CAPABILITY_HUB_UPSTREAM' nginx.conf.template || ! grep -q 'npm_raw_path' nginx.conf.template || ! grep -q 'no-store' nginx.conf.template || ! grep -q '/cover' nginx.conf.template || ! grep -q 'auth_resolve_sk' nginx.conf.template || ! grep -q '/mcp-artifacts/' nginx.conf.template || ! grep -q 'ONECHAT_SERVER_NAME' nginx.conf.template || ! grep -q 'onechat_upstream' nginx.conf.template || grep -q 'location ~ \^/(docs|redoc)(/|\$)' nginx.conf.template || ! grep -q '/assets/offline-preview/' nginx.conf.template || ! grep -q 'no-cache, must-revalidate' nginx.conf.template; then
        backup_nginx="nginx.conf.template.bak.${stamp}"
        while [[ -e "$backup_nginx" ]]; do
            backup_nginx="nginx.conf.template.bak.${stamp}.$$"
        done
        cp -p -- nginx.conf.template "$backup_nginx"
        cp -- "$src_dir/nginx.conf.template" nginx.conf.template
        NGINX_UPGRADED=1
        printf '==> [UPGRADE] Backed up legacy nginx.conf.template -> %s (replaced with new version)\n' "$backup_nginx"
    fi
}

sync_librechat_bundle() {
    local src_dir="$1"
    local stamp="$2"
    if [[ ! -d "$src_dir/librechat" ]]; then
        return 0
    fi
    local target_dir=""
    if [[ -n "${LIBRECHAT_DEPLOY_DIR:-}" ]]; then
        target_dir="$LIBRECHAT_DEPLOY_DIR"
    else
        local candidate
        for candidate in "$PWD/../librechat" "/opt/librechat" "$PWD/librechat"; do
            if [[ -f "$candidate/.env.librechat" ]]; then
                target_dir="$candidate"
                break
            fi
        done
        if [[ -z "$target_dir" ]]; then
            target_dir="$PWD/librechat"
        fi
    fi
    mkdir -p -- "$target_dir/assets"
    local cfg_file backup_file
    for cfg_file in librechat.yaml compose.librechat.yaml; do
        if [[ -f "$target_dir/$cfg_file" && -f "$src_dir/librechat/$cfg_file" ]] &&
            ! cmp -s "$target_dir/$cfg_file" "$src_dir/librechat/$cfg_file"; then
            backup_file="$target_dir/${cfg_file}.bak.${stamp}"
            cp -p -- "$target_dir/$cfg_file" "$backup_file"
            printf '==> [ONECHAT] Backed up %s -> %s\n' "$cfg_file" "$backup_file"
        fi
    done
    for cfg_file in librechat.yaml compose.librechat.yaml setup.sh cleanup-uploads.sh converge-models.py diagnose-rollout.sh .env.librechat.example README.md; do
        if [[ -f "$src_dir/librechat/$cfg_file" ]]; then
            cp -- "$src_dir/librechat/$cfg_file" "$target_dir/$cfg_file"
        fi
    done
    if [[ -d "$src_dir/librechat/assets" ]]; then
        find "$src_dir/librechat/assets" -maxdepth 1 -type f -exec cp -f -- {} "$target_dir/assets/" \;
        if [[ -d "$src_dir/librechat/assets/offline-preview" ]]; then
            mkdir -p -- "$target_dir/assets/offline-preview"
            cp -a -- "$src_dir/librechat/assets/offline-preview/." "$target_dir/assets/offline-preview/"
        fi
        if [[ -d "$src_dir/librechat/assets/themes" ]]; then
            mkdir -p -- "$target_dir/assets/themes"
            cp -a -- "$src_dir/librechat/assets/themes/." "$target_dir/assets/themes/"
        fi
    fi
    if [[ -d "$src_dir/librechat/evals" ]]; then
        mkdir -p -- "$target_dir/evals"
        cp -f -- "$src_dir/librechat/evals/"* "$target_dir/evals/"
    fi
    if [[ -d "$src_dir/librechat/patches" ]]; then
        mkdir -p -- "$target_dir/patches"
        local patch_file
        for patch_file in apply-zh-locale-patch.mjs zh-Hans-overrides.json apply-offline-preview-patch.mjs apply-brand-patch.mjs; do
            if [[ -f "$src_dir/librechat/patches/$patch_file" ]]; then
                cp -f -- "$src_dir/librechat/patches/$patch_file" "$target_dir/patches/$patch_file"
                sed -i 's/\r$//' "$target_dir/patches/$patch_file"
            fi
        done
    fi
    chmod +x "$target_dir/setup.sh" "$target_dir/cleanup-uploads.sh" "$target_dir/converge-models.py" "$target_dir/diagnose-rollout.sh" 2>/dev/null || true
    if [[ -f "$target_dir/setup.sh" ]]; then
        sed -i 's/\r$//' "$target_dir/setup.sh"
        chmod +x "$target_dir/setup.sh"
    fi
    if [[ -f "$target_dir/cleanup-uploads.sh" ]]; then
        sed -i 's/\r$//' "$target_dir/cleanup-uploads.sh"
        chmod +x "$target_dir/cleanup-uploads.sh"
    fi
    printf '==> [ONECHAT] Synced librechat bundle to %s (.env.librechat preserved)\n' "$target_dir"

    if [[ -f "$target_dir/.env.librechat" && "${LIBRECHAT_AUTO_RESTART:-1}" != "0" ]]; then
        local lc_running
        lc_running="$(docker ps --format '{{.Names}}' | grep -E 'librechat-librechat-1$|^librechat$' | head -n1 || true)"
        if [[ -n "$lc_running" ]]; then
            printf '==> [ONECHAT] Detected running container %s, validating and recreating librechat...\n' "$lc_running"
            if (cd -- "$target_dir" && bash ./setup.sh); then
                (cd -- "$target_dir" && "${compose[@]}" -f compose.librechat.yaml --env-file .env.librechat up -d --force-recreate librechat)
            else
                echo "WARNING: OneChat setup.sh reported issues; skipped automatic restart." >&2
            fi
        fi
    fi
}

backup_rgone_db() {
    local stamp="$1"
    if [[ ! -f data/app.db ]]; then
        return 0
    fi
    local py_bin=""
    if python3 -c 'import sqlite3' >/dev/null 2>&1; then
        py_bin="python3"
    elif python -c 'import sqlite3' >/dev/null 2>&1; then
        py_bin="python"
    fi
    if [[ -x ./backup-sqlite.sh && -n "$py_bin" ]]; then
        PYTHON_BIN="$py_bin" RGONE_DB="data/app.db" HUB_DB="/dev/null/nonexistent" BACKUP_DIR="data/backups" ./backup-sqlite.sh
    else
        local db_backup="data/app.db.bak.${stamp}"
        while [[ -e "$db_backup" ]]; do
            db_backup="data/app.db.bak.${stamp}.$$"
        done
        cp -p -- data/app.db "$db_backup"
        printf '==> [UPGRADE] Backed up SQLite database -> %s\n' "$db_backup"
    fi
}

start_and_check() {
    local started_at
    docker network inspect rgone-shared-net >/dev/null 2>&1 || docker network create rgone-shared-net
    started_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    if ! "${compose[@]}" up -d --wait "$@"; then
        "${compose[@]}" ps -a >&2 || true
        "${compose[@]}" logs --no-color --since "$started_at" --tail 80 app-release >&2 || true
        return 1
    fi
    "${compose[@]}" exec -T backend python -c '
from urllib.request import build_opener, ProxyHandler

opener = build_opener(ProxyHandler({}))
for path in ("/", "/health", "/market/index.json"):
    with opener.open("http://nginx" + path, timeout=5) as response:
        if response.status != 200:
            raise RuntimeError(f"{path}: HTTP {response.status}")
'
}

if [[ "${1:-}" == app ]]; then
    if [[ ! -f .env || ! -f compose.yaml || ! -f nginx.conf || ! -d data ]]; then
        echo "An existing RgOne deployment is required. Run sh install.sh with the full offline bundle first." >&2
        exit 1
    fi
    if [[ -z "$app_archive" ]]; then
        architecture="$(docker info --format '{{.Architecture}}')"
        case "$architecture" in
            x86_64|amd64) architecture=amd64 ;;
            aarch64|arm64) architecture=arm64 ;;
            *)
                printf 'Unsupported Docker architecture: %s\n' "$architecture" >&2
                exit 1
                ;;
        esac
        app_archive="../rgone-app-$architecture.tar.gz"
    fi
    if [[ ! -f "$app_archive" ]]; then
        printf 'Application update package not found: %s\n' "$app_archive" >&2
        exit 1
    fi
    "${compose[@]}" config --quiet
    stage="$(mktemp -d "$PWD/.rgone-app.XXXXXX")"
    trap 'if [[ "${stage%/*}" == "$PWD" && "${stage##*/}" == .rgone-app.* ]]; then rm -rf -- "$stage"; fi' EXIT
    tar --no-same-owner -xzf "$app_archive" -C "$stage" app
    (cd -- "$stage/app" && sha256sum -c SHA256SUMS)
    if [[ "${RGONE_INSTALL_SELF_UPDATED:-0}" != "1" && -f "$stage/app/install.sh" ]] &&
        ! cmp -s "$stage/app/install.sh" "$PWD/install.sh"; then
        echo "==> [UPGRADE] Detected newer install.sh in package, self-updating and re-executing..."
        cp -- "$stage/app/install.sh" "$PWD/install.sh"
        chmod +x "$PWD/install.sh"
        rm -rf -- "$stage"
        trap - EXIT
        RGONE_INSTALL_SELF_UPDATED=1 exec bash "$PWD/install.sh" app "$app_archive"
    fi
    docker image load -i "$stage/app/image.tar"
    if [[ -f "$stage/app/backup-sqlite.sh" ]]; then
        cp -- "$stage/app/backup-sqlite.sh" backup-sqlite.sh
        chmod +x backup-sqlite.sh
    fi
    if [[ -f "$stage/app/migrate-domain.sh" ]]; then
        cp -- "$stage/app/migrate-domain.sh" migrate-domain.sh
        chmod +x migrate-domain.sh
    fi
    if [[ -f "$stage/app/collect-system-metrics.py" ]]; then
        cp -- "$stage/app/collect-system-metrics.py" collect-system-metrics.py
        chmod +x collect-system-metrics.py
    fi
    if [[ -f "$stage/app/install-monitor-cron.sh" ]]; then
        cp -- "$stage/app/install-monitor-cron.sh" install-monitor-cron.sh
        chmod +x install-monitor-cron.sh
    fi
    upgrade_stamp="$(date +%Y%m%d_%H%M%S)"
    upgrade_compose_and_nginx_if_legacy "$stage/app" "$upgrade_stamp"
    recreate_services=(app-release backend)
    if [[ "$NGINX_UPGRADED" -eq 1 ]]; then
        render_nginx_conf
        recreate_services+=(nginx)
    elif [[ "$COMPOSE_UPGRADED" -eq 1 ]]; then
        recreate_services+=(nginx)
    fi
    app_port="$(read_env_var RGONE_PORT)"
    if [[ -n "$app_port" ]]; then
        export RGONE_PORT="$app_port"
    fi
    "${compose[@]}" stop backend
    backup_rgone_db "$upgrade_stamp"
    start_and_check --force-recreate "${recreate_services[@]}"
    sync_librechat_bundle "$stage/app" "$upgrade_stamp"
    echo "RgOne application updated. Published address:"
    "${compose[@]}" port nginx 80
    exit 0
fi

for component in python nginx verdaccio app; do
    (cd -- "incoming/$component" && sha256sum -c SHA256SUMS)
done

env_source=incoming/app/.env.docker.example
[[ ! -f .env ]] || env_source=.env
configured_port="$(awk '
    /^[[:space:]]*(export[[:space:]]+)?RGONE_PORT[[:space:]]*=/ {
        port = $0
        sub(/^[^=]*=[[:space:]]*/, "", port)
        sub(/[[:space:]]+#.*/, "", port)
        sub(/[[:space:]]+$/, "", port)
        gsub(/^["\047]|["\047]$/, "", port)
    }
    END {print port}
' "$env_source")"
configured_port="${configured_port:-8000}"
port="${RGONE_PORT:-$configured_port}"
if [[ ! "$port" =~ ^[1-9][0-9]{0,4}$ ]] || (( port > 65535 )); then
    echo "RGONE_PORT must be a TCP port from 1 to 65535." >&2
    exit 1
fi

if command -v ss >/dev/null 2>&1; then
    listeners="$(ss -H -ltn)"
elif command -v netstat >/dev/null 2>&1; then
    listeners="$(netstat -ltn)"
else
    echo "Cannot check host ports. Install ss (iproute2) or netstat and run install.sh again." >&2
    exit 1
fi
published_ports="$(docker ps --format '{{.Ports}}')"
own_port=
if [[ -f compose.yaml && -f .env ]]; then
    running_nginx="$("${compose[@]}" ps --status running --quiet nginx 2>/dev/null || true)"
    if [[ -n "$running_nginx" ]]; then
        own_port="$("${compose[@]}" port nginx 80 2>/dev/null || true)"
    fi
fi
port_in_use() {
    grep -Eq ":${1}([[:space:]]|$)" <<< "$listeners" ||
        grep -Fq ":${1}->" <<< "$published_ports"
}
if ! grep -Eq ":${port}$" <<< "$own_port" && port_in_use "$port"; then
    candidate="$port"
    while (( ++candidate <= 65535 )) && port_in_use "$candidate"; do
        :
    done
    if (( candidate > 65535 )); then
        echo "Port $port is in use. Set RGONE_PORT to an available port and run install.sh again." >&2
        exit 1
    fi
    if [[ ! -t 0 ]]; then
        printf 'Port %s is in use. Confirm an available port by running RGONE_PORT=%s sh install.sh.\n' \
            "$port" "$candidate" >&2
        exit 1
    fi
    printf 'Port %s is in use. Install RgOne on port %s instead? [y/N] ' "$port" "$candidate"
    read -r confirmation
    if [[ "$confirmation" != [yY] && "$confirmation" != [yY][eE][sS] ]]; then
        echo "Installation cancelled."
        exit 1
    fi
    port="$candidate"
fi
printf 'RgOne host port: %s\n' "$port"

if [[ ! -e .env ]]; then
    set +x
    printf 'Set the initial administrator password: ' >&2
    if ! IFS= read -rs admin_password; then
        printf '\nInstallation cancelled before setting the administrator password.\n' >&2
        exit 1
    fi
    printf '\nConfirm the administrator password: ' >&2
    if ! IFS= read -rs admin_password_confirmation; then
        printf '\nInstallation cancelled before confirming the administrator password.\n' >&2
        exit 1
    fi
    printf '\n' >&2
    if [[ "$admin_password" != "$admin_password_confirmation" ]]; then
        echo "Administrator passwords do not match." >&2
        exit 1
    fi
    if [[ -z "$admin_password" || "$admin_password" == *$'\r'* ]] ||
        (( $(printf '%s' "$admin_password" | wc -c) > 72 )); then
        echo "The administrator password must be 1 to 72 bytes and contain no carriage return." >&2
        exit 1
    fi
    encoded_admin_password="$(printf '%s' "$admin_password" | sed -e 's/[\\"]/\\&/g' -e 's/[$]/&&/g')"
    unset admin_password admin_password_confirmation
fi

for component in python nginx verdaccio app; do
    docker image load -i "incoming/$component/image.tar"
done

upgrade_stamp="$(date +%Y%m%d_%H%M%S)"
upgrade_compose_and_nginx_if_legacy incoming/app "$upgrade_stamp"

if [[ -f incoming/app/backup-sqlite.sh ]]; then
    cp -- incoming/app/backup-sqlite.sh backup-sqlite.sh
    chmod +x backup-sqlite.sh
fi

mkdir -p -- verdaccio data/verdaccio/storage/data data/storage/plugins
if [[ ! -e verdaccio/config.yaml && -f incoming/app/verdaccio/config.yaml ]]; then
    cp -- incoming/app/verdaccio/config.yaml verdaccio/config.yaml
fi

if grep -Fxq '    working_dir: /srv/rgone/current' compose.yaml; then
    changes=(-e 's|^    working_dir: /srv/rgone/current$|    working_dir: /|')
    if ! grep -Fxq '        cd /srv/rgone/current' compose.yaml; then
        if ! grep -q '^        export PYTHONPATH=' compose.yaml; then
            echo "Cannot update the backend working directory in the customized compose.yaml." >&2
            exit 1
        fi
        changes+=(-e '/^        export PYTHONPATH=/i\        cd /srv/rgone/current')
    fi
    if [[ ! -e compose.yaml.before-release-fix ]]; then
        cp -p -- compose.yaml compose.yaml.before-release-fix
    fi
    sed -i "${changes[@]}" compose.yaml
    echo "Updated the backend working directory in compose.yaml."
fi

if [[ ! -e .env ]]; then
    temp_env="$(mktemp .env.XXXXXX)"
    trap 'rm -f -- "$temp_env"' EXIT
    while IFS= read -r line || [[ -n "$line" ]]; do
        case "$line" in
            APP_SECRET_KEY=|JWT_SECRET=)
                value="$(od -An -v -N32 -tx1 /dev/urandom | tr -d '[:space:]')"
                printf '%s%s\n' "$line" "$value"
                ;;
            CAPABILITY_HUB_INTERNAL_SECRET=)
                value="$(od -An -v -N16 -tx1 /dev/urandom | tr -d '[:space:]')"
                printf '%s%s\n' "$line" "$value"
                ;;
            INTERNAL_PROXY_SECRET=)
                value="$(od -An -v -N32 -tx1 /dev/urandom | tr -d '[:space:]')"
                printf '%s%s\n' "$line" "$value"
                ;;
            INIT_ADMIN_PASSWORD=)
                printf 'INIT_ADMIN_PASSWORD="%s"\n' "$encoded_admin_password"
                ;;
            *) printf '%s\n' "$line" ;;
        esac
    done < incoming/app/.env.docker.example > "$temp_env"
    ln -- "$temp_env" .env
    rm -f -- "$temp_env"
    trap - EXIT
    unset encoded_admin_password INIT_ADMIN_PASSWORD
fi

if [[ "$port" != "$configured_port" ]]; then
    temp_env="$(mktemp .env.XXXXXX)"
    trap 'rm -f -- "$temp_env"' EXIT
    awk -v port="$port" '
        /^[[:space:]]*(export[[:space:]]+)?RGONE_PORT[[:space:]]*=/ {
            if (!written++) print "RGONE_PORT=" port
            next
        }
        {print}
        END {if (!written) print "RGONE_PORT=" port}
    ' .env > "$temp_env"
    mv -f -- "$temp_env" .env
    trap - EXIT
fi
export RGONE_PORT="$port"

render_nginx_conf

"${compose[@]}" config --quiet
mkdir -p -- data/verdaccio/storage/data data/storage/plugins
docker run --rm --pull=never --network none --user 0 \
    --mount "type=bind,src=$PWD/data,dst=/data" --entrypoint /bin/sh rgone-app:latest -ec '
        mkdir -p /data/verdaccio/storage/data /data/storage/plugins
        only_init_dirs=1
        for item in /data/* /data/.[!.]* /data/..?*; do
            [ -e "$item" ] || continue
            case "${item##*/}" in
                verdaccio|storage) ;;
                *) only_init_dirs=0; break ;;
            esac
        done
        if [ "$only_init_dirs" -eq 1 ]; then
            chown 10001:10001 /data
        fi
        chown -R 10001:10001 /data/verdaccio /data/storage
    '
"${compose[@]}" run --rm --no-deps -T --entrypoint /bin/sh app-release -ec '
    current=/release/current
    if [ -d "$current" ] && [ ! -L "$current" ]; then
        if ! rmdir "$current"; then
            echo "Cannot publish over a nonempty release directory: $current" >&2
            exit 1
        fi
    fi
'
verdaccio_user="$(read_env_var VERDACCIO_AUTH_USERNAME)"
verdaccio_pass="$(read_env_var VERDACCIO_AUTH_PASSWORD)"
if [[ -n "$verdaccio_user" && -n "$verdaccio_pass" && ! -s data/verdaccio/storage/htpasswd ]]; then
    "${compose[@]}" run --rm --no-deps -T app-release
    VERDACCIO_AUTH_USERNAME="$verdaccio_user" VERDACCIO_AUTH_PASSWORD="$verdaccio_pass" \
        "${compose[@]}" run --rm --no-deps -T --user 0 \
        -e VERDACCIO_AUTH_USERNAME -e VERDACCIO_AUTH_PASSWORD \
        --entrypoint /bin/sh backend -ec '
            PYTHONPATH=/srv/rgone/current/deps python -c "
import os, bcrypt
user = os.environ[\"VERDACCIO_AUTH_USERNAME\"]
pw = os.environ[\"VERDACCIO_AUTH_PASSWORD\"].encode(\"utf-8\")
hashed = bcrypt.hashpw(pw, bcrypt.gensalt(rounds=10)).decode(\"utf-8\")
os.makedirs(\"/app/data/verdaccio/storage\", exist_ok=True)
with open(\"/app/data/verdaccio/storage/htpasswd\", \"w\", encoding=\"utf-8\") as f:
    f.write(f\"{user}:{hashed}\n\")
"
            chown -R 10001:10001 /app/data/verdaccio
        '
    unset verdaccio_user verdaccio_pass
    echo "Initialized Verdaccio htpasswd for configured publisher account."
fi
start_and_check
sync_librechat_bundle "incoming/app" "$upgrade_stamp"

echo "RgOne installed. Published address:"
"${compose[@]}" port nginx 80
echo "Note: rgone-app-release-1 showing 'Exited (0)' is normal (frontend assets & built-in plugins init completed), not a service failure."
echo "Please check .env for default administrator credentials (INIT_ADMIN_USERNAME / INIT_ADMIN_PASSWORD) and CAPABILITY_HUB_UPSTREAM (current: $CAPABILITY_HUB_UPSTREAM)."
internal_secret_val="$(read_env_var CAPABILITY_HUB_INTERNAL_SECRET)"
if [[ -n "$internal_secret_val" ]]; then
    echo "Notice: Sync CAPABILITY_HUB_INTERNAL_SECRET in .env to Admin -> MCP Capability Hub -> rgone-portal -> Environment Config (RGONE_INTERNAL_SECRET)."
else
    echo "WARNING: CAPABILITY_HUB_INTERNAL_SECRET is empty in .env. Please set a 32+ char secret in .env and sync it to rgone-portal (RGONE_INTERNAL_SECRET)."
fi
unset internal_secret_val
