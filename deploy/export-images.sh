#!/usr/bin/env bash
if [ -z "${BASH_VERSION:-}" ]; then
    exec bash "$0" "$@"
fi
set -euo pipefail

usage() {
    echo "Usage: bash deploy/export-images.sh [app|all|python|nginx|verdaccio] [linux/amd64|linux/arm64]"
}

mode="${1:-app}"
case "$mode" in
    -h|--help) usage; exit 0 ;;
    all) components=(python nginx verdaccio app) ;;
    app|python|nginx|verdaccio) components=("$mode") ;;
    *) usage >&2; exit 2 ;;
esac
platform="${2:-linux/amd64}"
case "$platform" in
    linux/amd64|linux/arm64) ;;
    *) usage >&2; exit 2 ;;
esac
if (( $# > 2 )); then
    usage >&2
    exit 2
fi

local_images="${RGONE_USE_LOCAL_BASE_IMAGES:-0}"
use_buildx=true
if [[ "$mode" == app || "$mode" == all ]] &&
    { [[ "$local_images" == 1 ]] || ! docker buildx version >/dev/null 2>&1; }; then
    use_buildx=false
    native_platform="$(docker info --format '{{.OSType}}/{{.Architecture}}')"
    case "$native_platform" in
        linux/x86_64) native_platform=linux/amd64 ;;
        linux/aarch64) native_platform=linux/arm64 ;;
    esac
    if [[ "$native_platform" != "$platform" ]]; then
        printf 'Buildx is required to build %s on a %s Docker engine.\n' "$platform" "$native_platform" >&2
        exit 1
    fi
    if [[ "$local_images" == 1 ]]; then
        printf 'Using local base images on the Docker legacy builder for %s.\n' "$native_platform" >&2
    else
        printf 'Buildx unavailable. Using the Docker legacy builder for %s.\n' "$native_platform" >&2
    fi
fi

cd -- "$(dirname "${BASH_SOURCE[0]}")/.."
cd -P -- .
build_dir="$PWD/build"
mkdir -p -- "$build_dir"
if [[ "$(cd -- "$build_dir" && pwd -P)" != "$build_dir" ]]; then
    echo "The build directory must be inside the project." >&2
    exit 1
fi
stage="$(mktemp -d "$build_dir/.rgone-export.XXXXXX")"
cleanup() {
    if [[ "$stage" == "$build_dir"/.rgone-export.* && "$(cd -- "$stage" && pwd -P)" == "$stage" ]]; then
        rm -rf -- "$stage"
    fi
}
trap cleanup EXIT

arch="${platform#linux/}"
python_image="${RGONE_PYTHON_IMAGE:-python:3.11-slim-bookworm}"
nginx_image="${RGONE_NGINX_IMAGE:-nginx:1.28-alpine}"
verdaccio_image="${RGONE_VERDACCIO_IMAGE:-verdaccio/verdaccio:5}"
app_image=rgone-app:latest
build_args=(--build-arg "PY311_BASE_IMAGE=$python_image")
if [[ -n "${RGONE_PIP_INDEX_URL:-}" ]]; then
    build_args+=(--build-arg "PIP_INDEX_URL=$RGONE_PIP_INDEX_URL")
fi
if [[ -n "${RGONE_NPM_REGISTRY:-}" ]]; then
    build_args+=(--build-arg "NPM_CONFIG_REGISTRY=$RGONE_NPM_REGISTRY")
fi

prepare_image() {
    local image="$1" image_platform
    if [[ "$local_images" != 1 ]]; then
        docker pull --platform "$platform" "$image"
        return
    fi
    if ! image_platform="$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image" 2>/dev/null)"; then
        printf 'Required local base image is missing: %s. Load it for %s and rerun.\n' "$image" "$platform" >&2
        return 1
    fi
    if [[ "$image_platform" != "$platform" ]]; then
        printf 'Local base image %s has platform %s, expected %s.\n' "$image" "$image_platform" "$platform" >&2
        return 1
    fi
}

payload_dir="$stage"
archive_root="$mode"
filename="rgone-$mode-$arch.tar.gz"
if [[ "$mode" == all ]]; then
    archive_root=rgone
    filename="rgone-offline-$arch.tar.gz"
    payload_dir="$stage/$archive_root/incoming"
    mkdir -p -- "$payload_dir"
    cp -- deploy/install.sh deploy/backup-sqlite.sh "$stage/$archive_root/"
fi

for component in "${components[@]}"; do
    payload="$payload_dir/$component"
    mkdir -- "$payload"
    package_files=(image.tar)
    case "$component" in
        python)
            image="$python_image"
            prepare_image "$image"
            ;;
        nginx)
            image="$nginx_image"
            prepare_image "$image"
            ;;
        verdaccio)
            image="$verdaccio_image"
            prepare_image "$image"
            ;;
        app)
            image="$app_image"
            if [[ "$local_images" == 1 ]]; then
                prepare_image "$python_image"
                prepare_image node:22-bookworm-slim
                prepare_image busybox:1.37.0
            fi
            if "$use_buildx"; then
                docker buildx build --platform "$platform" --load \
                    "${build_args[@]}" --tag "$image" .
            else
                DOCKER_BUILDKIT=0 DOCKER_DEFAULT_PLATFORM= docker build \
                    "${build_args[@]}" --tag "$image" .
            fi
            mkdir -p -- "$payload/verdaccio" "$payload/librechat/assets/offline-preview" "$payload/librechat/assets/themes" "$payload/librechat/evals" "$payload/librechat/patches"
            cp -- compose.yaml .env.docker.example deploy/nginx.conf.template docs/DEPLOYMENT.md deploy/backup-sqlite.sh deploy/migrate-domain.sh deploy/collect-system-metrics.py deploy/install-monitor-cron.sh "$payload/"
            cp -- deploy/verdaccio/config.yaml "$payload/verdaccio/config.yaml"
            # 仅打包受版本控制的 OneChat 模板、品牌静态资源与补丁源码，严禁打入 .env.librechat 或运行期生成产物（patches/locale、patches/offline-preview、openidStrategy.js）
            cp -- deploy/librechat/librechat.yaml \
                deploy/librechat/compose.librechat.yaml \
                deploy/librechat/setup.sh \
                deploy/librechat/cleanup-uploads.sh \
                deploy/librechat/converge-models.py \
                deploy/librechat/diagnose-rollout.sh \
                deploy/librechat/.env.librechat.example \
                deploy/librechat/README.md \
                "$payload/librechat/"
            cp -- deploy/librechat/assets/onechat-logo.svg \
                deploy/librechat/assets/favicon-16x16.png \
                deploy/librechat/assets/favicon-32x32.png \
                deploy/librechat/assets/apple-touch-icon-180x180.png \
                deploy/librechat/assets/onechat-fast.png \
                deploy/librechat/assets/onechat-think.png \
                deploy/librechat/assets/onechat-brand.css \
                deploy/librechat/assets/onechat-brand.js \
                "$payload/librechat/assets/"
            cp -a -- deploy/librechat/assets/offline-preview/. \
                "$payload/librechat/assets/offline-preview/"
            if [[ -d deploy/librechat/assets/themes ]]; then
                cp -a -- deploy/librechat/assets/themes/. \
                    "$payload/librechat/assets/themes/"
            fi
            cp -- deploy/librechat/patches/apply-zh-locale-patch.mjs \
                deploy/librechat/patches/zh-Hans-overrides.json \
                deploy/librechat/patches/apply-offline-preview-patch.mjs \
                deploy/librechat/patches/apply-brand-patch.mjs \
                "$payload/librechat/patches/"
            cp -- deploy/librechat/evals/eval_dataset.json \
                deploy/librechat/evals/run_evals.py \
                "$payload/librechat/evals/"
            printf '\nRGONE_PYTHON_IMAGE=%s\nRGONE_NGINX_IMAGE=%s\nRGONE_VERDACCIO_IMAGE=%s\n' \
                "$python_image" "$nginx_image" "$verdaccio_image" >> "$payload/.env.docker.example"
            package_files+=(
                compose.yaml .env.docker.example nginx.conf.template DEPLOYMENT.md backup-sqlite.sh migrate-domain.sh collect-system-metrics.py install-monitor-cron.sh verdaccio/config.yaml
                librechat/librechat.yaml librechat/compose.librechat.yaml librechat/setup.sh librechat/cleanup-uploads.sh librechat/converge-models.py librechat/diagnose-rollout.sh librechat/.env.librechat.example librechat/README.md
                librechat/assets/onechat-logo.svg librechat/assets/favicon-16x16.png librechat/assets/favicon-32x32.png librechat/assets/apple-touch-icon-180x180.png librechat/assets/onechat-fast.png librechat/assets/onechat-think.png librechat/assets/onechat-brand.css librechat/assets/onechat-brand.js
                librechat/patches/apply-zh-locale-patch.mjs librechat/patches/zh-Hans-overrides.json librechat/patches/apply-offline-preview-patch.mjs librechat/patches/apply-brand-patch.mjs
                librechat/evals/eval_dataset.json librechat/evals/run_evals.py
            )
            while IFS= read -r offline_rel; do
                package_files+=("$offline_rel")
            done < <(cd -- "$payload" && LC_ALL=C find librechat/assets/offline-preview -type f | LC_ALL=C sort)
            while IFS= read -r theme_rel; do
                package_files+=("$theme_rel")
            done < <(cd -- "$payload" && LC_ALL=C find librechat/assets/themes -type f | LC_ALL=C sort)
            if [[ "$mode" == app ]]; then
                cp -- deploy/install.sh "$payload/"
                package_files+=(install.sh)
            fi
            ;;
    esac
    docker image save --output "$payload/image.tar" "$image"
    (cd -- "$payload" && sha256sum -- "${package_files[@]}" > SHA256SUMS)
done

tar -czf "$stage/$filename" -C "$stage" "$archive_root"
mv -f -- "$stage/$filename" "$build_dir/$filename"
(cd -- "$build_dir" && sha256sum -- "$filename" > "${filename}.sha256")
echo "Created build/$filename and build/${filename}.sha256"
