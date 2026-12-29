#!/bin/bash
# Compile only a producer's assigned release programs and auxiliary tools.
set -euo pipefail
part=${1:?usage: bash ci/linux-gauntlet-build.sh a\|b}
BORE_ROOT=$(cd "$(dirname "$0")/.." && pwd)
export BORE_ROOT
cd "$BORE_ROOT"
[[ $part == a || $part == b ]]
names=$(python3 -I ci/linux-gauntlet-artifact.py names "$part")
release=()
while IFS= read -r name; do release+=("$name"); done <<< "$names"
tools/build "${release[@]}"
if [[ $part == b ]]; then exit 0; fi

# The host signal-number table checked dynamic development and release
# builds. The container tools instead need executables linked with -static.
tools/build --dev kill
. tools/lib-toolchain.sh
mkdir -p target/ci-static/{release,dev} target/ci-support
"${CC:-cc}" -O0 -pthread -o target/ci-support/symbols-plant tools/multicalltest-symbols-plant.c
wrap=$(mktemp -d "${RUNNER_TEMP:?}/bore-static-cc.XXXXXX")
trap 'rm -rf "$wrap"' EXIT
printf '#!/bin/sh\nexec "%s" -static "$@"\n' "$(command -v cc)" > "$wrap/cc"
chmod +x "$wrap/cc"
export PATH="$wrap:$PATH"
static=$(python3 -I ci/linux-gauntlet-artifact.py static-names a)
for tier in release dev; do
    flags=()
    if [[ $tier == release ]]; then flags=(--release); fi
    while IFS= read -r name; do
        "$WOLF" build "${flags[@]}" --no-cache --deny-warnings "src/$name.lu" -o "target/ci-static/$tier/$name"
        printf 'build: target/ci-static/%s/%s\n' "$tier" "$name"
    done <<< "$static"
done
