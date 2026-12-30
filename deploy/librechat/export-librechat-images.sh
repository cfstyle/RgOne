#!/usr/bin/env bash
if [ -z "${BASH_VERSION:-}" ]; then
    exec bash "$0" "$@"
fi
set -euo pipefail

usage() {
    echo "Usage: bash deploy/librechat/export-librechat-images.sh [all|core] [linux/amd64|linux/arm64] [--with-rag]"
}

with_rag=0
pos_args=()
for arg in "$@"; do
    case "$arg" in
        --with-rag) with_rag=1 ;;
        -h|--help) usage; exit 0 ;;
        *) pos_args+=("$arg") ;;
    esac
done
mode="${pos_args[0]:-all}"
case "$mode" in
    all|core) ;;
    *) usage >&2; exit 2 ;;
esac

platform="${pos_args[1]:-linux/amd64}"
case "$platform" in
    linux/amd64|linux/arm64) ;;
    *) usage >&2; exit 2 ;;
esac

if (( ${#pos_args[@]} > 2 )); then
    usage >&2
    exit 2
fi

arch="${platform#linux/}"

LIBRECHAT_IMAGE="${LIBRECHAT_IMAGE:-ghcr.io/librechat-ai/librechat:v0.8.9}"
LIBRECHAT_MONGO_IMAGE="${LIBRECHAT_MONGO_IMAGE:-mongo:7.0}"
LIBRECHAT_MEILI_IMAGE="${LIBRECHAT_MEILI_IMAGE:-getmeili/meilisearch:v1.12.3}"
LIBRECHAT_RAG_IMAGE="${LIBRECHAT_RAG_IMAGE:-ghcr.io/danny-avila/librechat-rag-api-dev-lite:latest}"
LIBRECHAT_PGVECTOR_IMAGE="${LIBRECHAT_PGVECTOR_IMAGE:-pgvector/pgvector:0.8.0-pg15-trixie}"

images=("$LIBRECHAT_IMAGE" "$LIBRECHAT_MONGO_IMAGE")
if [[ "$mode" == "all" ]]; then
    images+=("$LIBRECHAT_MEILI_IMAGE" "$LIBRECHAT_RAG_IMAGE" "$LIBRECHAT_PGVECTOR_IMAGE")
elif (( with_rag == 1 )); then
    images+=("$LIBRECHAT_RAG_IMAGE" "$LIBRECHAT_PGVECTOR_IMAGE")
fi

cd -- "$(dirname "${BASH_SOURCE[0]}")/../.."
cd -P -- .
build_dir="$PWD/build"
mkdir -p -- "$build_dir"

stage="$(mktemp -d "$build_dir/.librechat-export.XXXXXX")"
cleanup() {
    if [[ "$stage" == "$build_dir"/.librechat-export.* && "$(cd -- "$stage" && pwd -P)" == "$stage" ]]; then
        rm -rf -- "$stage"
    fi
}
trap cleanup EXIT

bundle_root="$stage/librechat-offline-$mode-$arch"
mkdir -p -- "$bundle_root/tiktoken_cache"

echo "==> 1/4 Pulling images for $platform ($mode)..."
for img in "${images[@]}"; do
    echo "    docker pull --platform $platform $img"
    docker pull --platform "$platform" "$img"
done

echo "==> 2/4 Saving Docker images to images.tar..."
docker save -o "$bundle_root/images.tar" "${images[@]}"

if [[ "$mode" == "all" ]]; then
    echo "==> 3/4 Pre-warming tiktoken offline cache (cl100k_base, o200k_base)..."
    docker run --rm \
        --platform "$platform" \
        -e TIKTOKEN_CACHE_DIR=/cache \
        -v "$bundle_root/tiktoken_cache:/cache" \
        "$LIBRECHAT_RAG_IMAGE" \
        python -c "import tiktoken; [tiktoken.get_encoding(n) for n in ('cl100k_base', 'o200k_base')]; print('tiktoken cache ready')" \
        || echo "WARN: tiktoken cache pre-warm skipped (check network or image python entrypoint)"
else
    echo "==> 3/4 Skipping tiktoken pre-warm in core mode."
fi

{
    echo "# LibreChat offline bundle manifest"
    echo "mode=$mode"
    echo "platform=$platform"
    echo "exported_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo ""
    for img in "${images[@]}"; do
        img_id="$(docker image inspect --format '{{.Id}}' "$img" 2>/dev/null || echo unknown)"
        echo "$img  $img_id"
    done
} > "$bundle_root/manifest.txt"

cat << 'IMPORT_EOF' > "$bundle_root/import.sh"
#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname "${BASH_SOURCE[0]}")"
DATA_DIR="${LIBRECHAT_DATA_DIR:-/data/librechat}"

echo "==> Loading Docker images from images.tar..."
docker load -i ./images.tar

echo "==> Preparing persistent directories under $DATA_DIR..."
mkdir -p "$DATA_DIR"/{uploads,images,logs,mongodb,meili_data,pgdata,tiktoken_cache}
if [ -d ./tiktoken_cache ] && [ -n "$(ls -A ./tiktoken_cache 2>/dev/null || true)" ]; then
    cp -f ./tiktoken_cache/* "$DATA_DIR/tiktoken_cache/"
    echo "==> Copied tiktoken offline cache to $DATA_DIR/tiktoken_cache/"
fi

echo "==> Done. Loaded images:"
cat ./manifest.txt
IMPORT_EOF
chmod +x "$bundle_root/import.sh"

out_file="$build_dir/librechat-offline-$mode-$arch.tar.gz"
echo "==> 4/4 Compressing bundle to $out_file..."
tar -C "$stage" -czf "$out_file" "$(basename "$bundle_root")"

if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$out_file" > "$out_file.sha256"
    cat "$out_file.sha256"
elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$out_file" > "$out_file.sha256"
    cat "$out_file.sha256"
fi

ls -lh "$out_file"
