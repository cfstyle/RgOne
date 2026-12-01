#!/bin/sh
set -eu

repo="$(cd "$(dirname "$0")/.." && pwd -P)"
exec node "$repo/deploy/build-builtin-plugins.mjs" "${1:-$repo/build/builtin-plugins}"
