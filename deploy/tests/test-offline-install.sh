#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
tmp_dir="$(cd -- "${TMPDIR:-/tmp}" && pwd -P)"
fixture="$(mktemp -d "$tmp_dir/rgone-install-test.XXXXXX")"
trap 'case "$(cd "$fixture" && pwd -P)" in "$tmp_dir"/rgone-install-test.*) rm -rf -- "$fixture";; esac' EXIT
mkdir -p -- "$fixture/deploy/verdaccio" "$fixture/docs" "$fixture/bin"
cp -- deploy/{export-images.sh,install.sh,nginx.conf.template,backup-sqlite.sh} "$fixture/deploy/"
cp -- deploy/verdaccio/config.yaml "$fixture/deploy/verdaccio/config.yaml"
cp -- compose.yaml .env.docker.example "$fixture/"
cp -- docs/DEPLOYMENT.md "$fixture/docs/"
cd -- "$fixture"

cat > bin/docker <<'DOCKER'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >> "$DOCKER_TEST_LOG"
case "$1 $2" in
    'buildx version') test "${DOCKER_TEST_BUILDX:-1}" = 1 ;;
    'info --format')
        if [[ "$3" == '{{.OSType}}/{{.Architecture}}' ]]; then
            echo linux/x86_64
        elif [[ "$3" == '{{.Architecture}}' ]]; then
            echo "${DOCKER_TEST_ARCHITECTURE:-x86_64}"
        fi
        ;;
    'build --build-arg') test "${DOCKER_BUILDKIT:-}" = 0 ;;
    'image save') printf 'simulated image %s\n' "$5" > "$4" ;;
    'image load') test -s "$4" ;;
    'image inspect')
        test "${DOCKER_TEST_IMAGE_MISSING:-}" != "$5"
        echo linux/amd64
        ;;
    'compose port') echo "0.0.0.0:${RGONE_PORT:-8000}" ;;
    'ps --format')
        if [[ "${DOCKER_TEST_PORT_CONFLICT:-0}" == 1 ]]; then
            echo '0.0.0.0:8001->80/tcp'
        fi
        ;;
    'compose ps')
        if [[ "$3" == --status && "${DOCKER_TEST_OWN_NGINX:-0}" == 1 ]]; then
            echo rgone-nginx-fixture
        fi
        ;;
    'compose version') test "${DOCKER_TEST_COMPOSE_PLUGIN:-1}" = 1 ;;
    'compose run')
        if [[ "$*" == *'app-release -ec '* ]]; then
            command="${!#}"
            command="${command//\/release\/current/$DOCKER_TEST_RELEASE/current}"
            sh -ec "$command"
        elif [[ "$*" == *' app-release' ]]; then
            :
        elif [[ "$*" == *' backend -ec '* ]]; then
            mkdir -p -- data/verdaccio/storage
            printf '%s:$2b$10$mockhashforofflineinstalltest\n' "${VERDACCIO_AUTH_USERNAME:-publisher}" > data/verdaccio/storage/htpasswd
        else
            exit 1
        fi
        ;;
    'compose up') test "${DOCKER_TEST_FAIL_UP:-0}" = 0 ;;
    'compose stop') test "$3" = backend ;;
    'network inspect') test "${DOCKER_TEST_NETWORK_EXISTS:-0}" = 1 ;;
    'network create') test "$3" = rgone-shared-net ;;
    'pull --platform'|'buildx build'|'run --rm'|'compose config'|'compose exec'|'compose logs') ;;
    *) exit 1 ;;
esac
DOCKER
cat > bin/docker-compose <<'COMPOSE'
#!/usr/bin/env bash
DOCKER_TEST_COMPOSE_PLUGIN=1 exec docker compose "$@"
COMPOSE
cat > bin/ss <<'SS'
#!/usr/bin/env bash
if [[ "${DOCKER_TEST_PORT_CONFLICT:-0}" == 1 ]]; then
    echo 'LISTEN 0 128 0.0.0.0:8000 0.0.0.0:*'
fi
SS
chmod +x bin/docker bin/docker-compose bin/ss
export PATH="$fixture/bin:$PATH"
export DOCKER_TEST_LOG="$fixture/docker.log"
export DOCKER_TEST_RELEASE="$fixture/release-volume"
mkdir -- "$DOCKER_TEST_RELEASE"
export RGONE_PYTHON_IMAGE=registry.test/shared/python:3.11
export RGONE_NGINX_IMAGE=registry.test/shared/nginx:stable
export RGONE_VERDACCIO_IMAGE=registry.test/shared/verdaccio:5

bash deploy/export-images.sh all linux/arm64
grep -Fq 'buildx build --platform linux/arm64 --load' docker.log
test "$(find build -maxdepth 1 -name 'rgone-*.tar.gz' | wc -l)" -eq 1
test -s build/rgone-offline-arm64.tar.gz.sha256
tar --no-same-owner -xzf build/rgone-offline-arm64.tar.gz
cmp deploy/install.sh rgone/install.sh
cmp deploy/backup-sqlite.sh rgone/backup-sqlite.sh
if sh rgone/install.sh app > app-preflight.log 2>&1; then
    echo "App update accepted an uninstalled deployment" >&2
    exit 1
fi
grep -Fq 'An existing RgOne deployment is required.' app-preflight.log
if DOCKER_TEST_PORT_CONFLICT=1 bash rgone/install.sh </dev/null > preflight.log 2>&1; then
    echo "Installer continued without confirming an alternative port" >&2
    exit 1
fi
grep -Fq 'RGONE_PORT=8002 sh install.sh' preflight.log
test ! -e rgone/.env
if grep -q '^image load ' docker.log; then
    echo "Installer imported images before port confirmation" >&2
    exit 1
fi
if printf '%s\n' 'one fixture password' 'different fixture password' | bash rgone/install.sh > mismatch.log 2>&1; then
    echo "Installer accepted different confirmation" >&2
    exit 1
fi
grep -Fq 'Administrator passwords do not match.' mismatch.log
test ! -e rgone/.env
if grep -q '^image load ' docker.log; then
    echo "Installer imported images before password confirmation" >&2
    exit 1
fi
if printf '\n\n' | bash rgone/install.sh > empty.log 2>&1; then
    echo "Installer accepted an empty password" >&2
    exit 1
fi
test ! -e rgone/.env

fixture_password='test ${FIXTURE_VAR} "quoted" \path'
printf '%s\n' "$fixture_password" "$fixture_password" |
    DOCKER_TEST_COMPOSE_PLUGIN=0 bash rgone/install.sh > install.log 2>&1
grep -Fq 'Set the initial administrator password:' install.log
grep -Fq 'Confirm the administrator password:' install.log
if grep -Fq "$fixture_password" install.log; then
    echo "Installer printed the password" >&2
    exit 1
fi
grep -Fxq 'INIT_ADMIN_PASSWORD="test $${FIXTURE_VAR} \"quoted\" \\path"' rgone/.env
test "$(grep -c '^image load ' docker.log)" -eq 4
grep -Fxq 'network create rgone-shared-net' docker.log
grep -Fxq 'compose up -d --wait' docker.log
grep -Fq 'compose exec -T backend python -c' docker.log
grep -Fq "Exited (0)" install.log
grep -Fq "CAPABILITY_HUB_UPSTREAM" install.log
grep -Fq 'set $hub_core hub-core:8080;' rgone/nginx.conf
grep -Fq 'map $request_uri $npm_raw_path' rgone/nginx.conf
grep -Fq 'proxy_pass http://$rgone_verdaccio$npm_raw_path;' rgone/nginx.conf
for nginx_var in '$http_host' '$remote_addr' '$scheme' '$request_uri'; do
    grep -Fq "$nginx_var" rgone/nginx.conf
done
grep -Fxq "RGONE_PYTHON_IMAGE=$RGONE_PYTHON_IMAGE" rgone/.env
grep -Fxq "RGONE_NGINX_IMAGE=$RGONE_NGINX_IMAGE" rgone/.env
grep -Fxq "RGONE_VERDACCIO_IMAGE=$RGONE_VERDACCIO_IMAGE" rgone/.env
for key in APP_SECRET_KEY JWT_SECRET; do
    grep -Eq "^${key}=[0-9a-f]{64}$" rgone/.env
done

env_checksum="$(sha256sum rgone/.env)"
printf '# local configuration\n' >> rgone/nginx.conf.template
printf 'existing data\n' > rgone/data/sentinel
printf '# local compose settings\n' >> rgone/compose.yaml
sed -i -e 's|^    working_dir: /$|    working_dir: /srv/rgone/current|' \
    -e '/^        cd \/srv\/rgone\/current$/d' rgone/compose.yaml
legacy_compose_checksum="$(sha256sum < rgone/compose.yaml)"
mkdir -- "$DOCKER_TEST_RELEASE/current"
DOCKER_TEST_NETWORK_EXISTS=1 sh rgone/install.sh
test ! -e "$DOCKER_TEST_RELEASE/current"
test "$legacy_compose_checksum" = "$(sha256sum < rgone/compose.yaml.before-release-fix)"
grep -Fxq '    working_dir: /' rgone/compose.yaml
test "$(grep -Fxc '        cd /srv/rgone/current' rgone/compose.yaml)" -eq 1
grep -Fxq '# local compose settings' rgone/compose.yaml
sed -i 's|^CAPABILITY_HUB_UPSTREAM=.*|CAPABILITY_HUB_UPSTREAM=10.0.0.5:8002|' rgone/.env
DOCKER_TEST_NETWORK_EXISTS=1 bash rgone/install.sh </dev/null
grep -Fq 'set $hub_core 10.0.0.5:8002;' rgone/nginx.conf
for nginx_var in '$http_host' '$remote_addr' '$scheme' '$request_uri'; do
    grep -Fq "$nginx_var" rgone/nginx.conf
done
sed -i 's|^CAPABILITY_HUB_UPSTREAM=.*|CAPABILITY_HUB_UPSTREAM=hub-core:8080|' rgone/.env
env_checksum="$(sha256sum rgone/.env)"
DOCKER_TEST_NETWORK_EXISTS=1 bash rgone/install.sh </dev/null
test "$(grep -Fxc '        cd /srv/rgone/current' rgone/compose.yaml)" -eq 1
test "$env_checksum" = "$(sha256sum rgone/.env)"
grep -Fxq '# local configuration' rgone/nginx.conf
grep -Fxq 'existing data' rgone/data/sentinel

starts="$(grep -c '^compose up ' docker.log)"
mkdir -- "$DOCKER_TEST_RELEASE/current"
printf 'existing release data\n' > "$DOCKER_TEST_RELEASE/current/sentinel"
if bash rgone/install.sh; then
    echo "Installer accepted a nonempty current directory" >&2
    exit 1
fi
test "$starts" -eq "$(grep -c '^compose up ' docker.log)"
grep -Fxq 'existing release data' "$DOCKER_TEST_RELEASE/current/sentinel"
rm -- "$DOCKER_TEST_RELEASE/current/sentinel"
rmdir -- "$DOCKER_TEST_RELEASE/current"

if DOCKER_TEST_FAIL_UP=1 bash rgone/install.sh; then
    echo "Installer ignored a startup failure" >&2
    exit 1
fi
grep -Eq '^compose logs --no-color --since .+ --tail 80 app-release$' docker.log

DOCKER_TEST_PORT_CONFLICT=1 DOCKER_TEST_OWN_NGINX=1 RGONE_PORT=8000 bash rgone/install.sh </dev/null
DOCKER_TEST_PORT_CONFLICT=1 RGONE_PORT=8002 sh rgone/install.sh </dev/null
grep -Fxq 'RGONE_PORT=8002' rgone/.env
grep -Fxq 'existing data' rgone/data/sentinel

loads="$(grep -c '^image load ' docker.log)"
printf 'damaged image\n' > rgone/incoming/app/image.tar
if bash rgone/install.sh; then
    echo "Installer accepted an invalid checksum" >&2
    exit 1
fi
test "$loads" -eq "$(grep -c '^image load ' docker.log)"

DOCKER_TEST_BUILDX=0 sh deploy/export-images.sh app
grep -Fxq "build --build-arg PY311_BASE_IMAGE=$RGONE_PYTHON_IMAGE --tag rgone-app:latest ." docker.log
tar -tzf build/rgone-app-amd64.tar.gz > app-archive.list
grep -Fxq app/image.tar app-archive.list
grep -Fxq app/backup-sqlite.sh app-archive.list
cp -- build/rgone-app-amd64.tar.gz .
tar -xzf rgone-app-amd64.tar.gz -C rgone --strip-components=1 app/install.sh
cmp deploy/install.sh rgone/install.sh
renamed_archive='build/previous app.tar.gz'
cp -- rgone-app-amd64.tar.gz "$renamed_archive"
mkdir -- damaged
tar -xzf rgone-app-amd64.tar.gz -C damaged
printf 'damaged update image\n' >> damaged/app/image.tar
tar -czf damaged.tar.gz -C damaged app
updates_start="$(wc -l < docker.log)"
if sh rgone/install.sh app damaged.tar.gz > damaged.log 2>&1; then
    echo "App update accepted a damaged package" >&2
    exit 1
fi
grep -Fq 'image.tar: FAILED' damaged.log
tail -n "+$(( updates_start + 1 ))" docker.log > failed-update.log
if grep -Eq '^(image load|compose (stop|up)) ' failed-update.log; then
    echo "App update modified the deployment before validating the package" >&2
    exit 1
fi
if DOCKER_TEST_ARCHITECTURE=aarch64 sh rgone/install.sh app > missing.log 2>&1; then
    echo "App update accepted a missing ARM64 package" >&2
    exit 1
fi
grep -Fq 'Application update package not found: ../rgone-app-arm64.tar.gz' missing.log
compose_checksum="$(sha256sum rgone/compose.yaml)"
nginx_checksum="$(sha256sum rgone/nginx.conf)"
env_checksum="$(sha256sum rgone/.env)"
updates_start="$(wc -l < docker.log)"
sh rgone/install.sh app </dev/null > update.log 2>&1
DOCKER_TEST_COMPOSE_PLUGIN=0 sh rgone/install.sh app "$renamed_archive" </dev/null >> update.log 2>&1
tail -n "+$(( updates_start + 1 ))" docker.log > docker-update.log
test "$(grep -c '^image load .*\.rgone-app\..*/app/image.tar$' docker-update.log)" -eq 2
test "$(grep -c '^image load ' docker-update.log)" -eq 2
test "$(grep -Fxc 'compose stop backend' docker-update.log)" -eq 2
test "$(grep -Fxc 'compose up -d --wait --force-recreate app-release backend' docker-update.log)" -eq 2
test "$(grep -Fc 'compose exec -T backend python -c' docker-update.log)" -eq 2
grep -Fq 'RgOne application updated.' update.log
test "$compose_checksum" = "$(sha256sum rgone/compose.yaml)"
test "$nginx_checksum" = "$(sha256sum rgone/nginx.conf)"
test "$env_checksum" = "$(sha256sum rgone/.env)"
grep -Fxq 'existing data' rgone/data/sentinel
test -z "$(find rgone -maxdepth 1 -name '.rgone-app.*' -print)"
pulls="$(grep -c '^pull ' docker.log)"
if DOCKER_TEST_BUILDX=0 bash deploy/export-images.sh all linux/arm64; then
    echo "Legacy builder accepted an unsupported cross-platform build" >&2
    exit 1
fi
test "$pulls" -eq "$(grep -c '^pull ' docker.log)"
RGONE_USE_LOCAL_BASE_IMAGES=1 RGONE_PIP_INDEX_URL=https://pypi.example.test/simple/ \
    RGONE_NPM_REGISTRY=https://npm.example.test/ bash deploy/export-images.sh all
grep -Fq 'image inspect --format {{.Os}}/{{.Architecture}} node:22-bookworm-slim' docker.log
grep -Fq 'image inspect --format {{.Os}}/{{.Architecture}} busybox:1.37.0' docker.log
grep -Fq -- '--build-arg PIP_INDEX_URL=https://pypi.example.test/simple/ --build-arg NPM_CONFIG_REGISTRY=https://npm.example.test/' docker.log
test "$pulls" -eq "$(grep -c '^pull ' docker.log)"
builds="$(grep -c '^build --build-arg ' docker.log)"
if RGONE_USE_LOCAL_BASE_IMAGES=1 DOCKER_TEST_IMAGE_MISSING=busybox:1.37.0 bash deploy/export-images.sh app; then
    echo "Exporter accepted a missing local base image" >&2
    exit 1
fi
test "$builds" -eq "$(grep -c '^build --build-arg ' docker.log)"

# Test legacy compose.yaml / nginx.conf auto-backup & upgrade + htpasswd initialization
tar --no-same-owner -xzf build/rgone-offline-amd64.tar.gz rgone/incoming/app/image.tar
cat > rgone/compose.yaml <<'LEGACY_COMPOSE'
services:
  backend:
    image: python:3.11-slim-bookworm
LEGACY_COMPOSE
rm -f rgone/nginx.conf.template
cat > rgone/nginx.conf <<'LEGACY_NGINX'
server {
    listen 80;
}
LEGACY_NGINX
printf 'VERDACCIO_AUTH_USERNAME=rgone-pub\nVERDACCIO_AUTH_PASSWORD=secret-pass\n' >> rgone/.env
rm -f rgone/data/verdaccio/storage/htpasswd
sh rgone/install.sh > upgrade.log 2>&1
test -n "$(find rgone -maxdepth 1 -name 'compose.yaml.bak.*' -print -quit)"
test -n "$(find rgone -maxdepth 1 -name 'nginx.conf.bak.*' -print -quit)"
grep -Fq 'verdaccio:' rgone/compose.yaml
grep -Fq 'rgone-shared-net' rgone/compose.yaml
grep -Fq 'map $request_uri $npm_raw_path' rgone/nginx.conf
grep -Fq '/npm/' rgone/nginx.conf
grep -Fq '/mcp' rgone/nginx.conf
grep -Fq 'Backed up legacy compose.yaml' upgrade.log
grep -Fq 'Backed up legacy nginx.conf' upgrade.log
grep -Fq 'rgone-pub:' rgone/data/verdaccio/storage/htpasswd

# Test sh install.sh app incremental upgrade with legacy compose/nginx + SQLite backup + .env/port/verdaccio preservation
sed -i 's|^CAPABILITY_HUB_UPSTREAM=.*|CAPABILITY_HUB_UPSTREAM=10.0.0.9:8002|' rgone/.env
printf '# custom verdaccio config\n' >> rgone/verdaccio/config.yaml
verdaccio_checksum="$(sha256sum rgone/verdaccio/config.yaml)"
env_checksum="$(sha256sum rgone/.env)"
if python3 -c 'import sqlite3' >/dev/null 2>&1; then
    python3 -c 'import sqlite3; c=sqlite3.connect("rgone/data/app.db"); c.execute("CREATE TABLE IF NOT EXISTS t(x INT)"); c.execute("INSERT INTO t VALUES (42)"); c.commit(); c.close()'
elif python -c 'import sqlite3' >/dev/null 2>&1; then
    python -c 'import sqlite3; c=sqlite3.connect("rgone/data/app.db"); c.execute("CREATE TABLE IF NOT EXISTS t(x INT)"); c.execute("INSERT INTO t VALUES (42)"); c.commit(); c.close()'
else
    printf 'sqlite-placeholder\n' > rgone/data/app.db
fi
rm -f rgone/compose.yaml.bak.* rgone/nginx.conf.bak.* rgone/nginx.conf.template.bak.* rgone/data/app.db.bak.*
rm -rf rgone/data/backups
cat > rgone/compose.yaml <<'LEGACY_COMPOSE_APP'
services:
  backend:
    image: python:3.11-slim-bookworm
LEGACY_COMPOSE_APP
rm -f rgone/nginx.conf.template
cat > rgone/nginx.conf <<'LEGACY_NGINX_APP'
server {
    listen 80;
}
LEGACY_NGINX_APP
app_upgrade_start="$(wc -l < docker.log)"
sh rgone/install.sh app rgone-app-amd64.tar.gz </dev/null > app-upgrade.log 2>&1
tail -n "+$(( app_upgrade_start + 1 ))" docker.log > docker-app-upgrade.log
test "$env_checksum" = "$(sha256sum rgone/.env)"
test "$verdaccio_checksum" = "$(sha256sum rgone/verdaccio/config.yaml)"
grep -Fxq 'RGONE_PORT=8002' rgone/.env
test -n "$(find rgone -maxdepth 1 -name 'compose.yaml.bak.*' -print -quit)"
test -n "$(find rgone -maxdepth 1 -name 'nginx.conf.bak.*' -print -quit)"
test -n "$(find rgone/data -maxdepth 2 \( -name 'rgone-app-*.db' -o -name 'app.db.bak.*' \) -print -quit)"
grep -Fq 'rgone-shared-net' rgone/compose.yaml
grep -Fq 'set $hub_core 10.0.0.9:8002;' rgone/nginx.conf
grep -Fq 'map $request_uri $npm_raw_path' rgone/nginx.conf
grep -Fxc 'compose stop backend' docker-app-upgrade.log | grep -Fxq '1'
grep -Fxc 'compose up -d --wait --force-recreate app-release backend nginx' docker-app-upgrade.log | grep -Fxq '1'
grep -Fq '0.0.0.0:8002' app-upgrade.log

# Test install.sh app self-update and infinite-loop guard
printf '# stale local installer\n' >> rgone/install.sh
if cmp -s deploy/install.sh rgone/install.sh; then
    echo "Expected rgone/install.sh to differ before self-update test" >&2
    exit 1
fi
self_update_start="$(wc -l < docker.log)"
sh rgone/install.sh app rgone-app-amd64.tar.gz </dev/null > self-update.log 2>&1
tail -n "+$(( self_update_start + 1 ))" docker.log > docker-self-update.log
cmp deploy/install.sh rgone/install.sh
grep -Fq 'Detected newer install.sh in package, self-updating and re-executing...' self-update.log
grep -Fq 'RgOne application updated.' self-update.log
test "$(grep -Fxc 'compose stop backend' docker-self-update.log)" -eq 1
test "$(grep -Fxc 'compose up -d --wait --force-recreate app-release backend' docker-self-update.log)" -eq 1

echo "Offline installation tests passed"
