#!/usr/bin/env bash
# Build the published, unbundled npm entry point with the official tsn distribution.
set -euo pipefail
umask 022
if [[ $# != 1 || ! "$1" =~ ^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]; then
    echo 'Usage: scripts/build.sh <X.Y.Z>' >&2
    exit 2
fi
version=$1
case $(uname -s)-$(uname -m) in
    Linux-x86_64) target=linux-x64 ;;
    Linux-aarch64|Linux-arm64) target=linux-arm64 ;;
    Darwin-arm64) target=darwin-arm64 ;;
    *) echo 'Build on Linux x86_64, Linux arm64 or macOS arm64.' >&2; exit 1 ;;
esac
scripts=$(cd "$(dirname "$0")" && pwd -P)
root=$(cd "$scripts/.." && pwd -P)
tsn=$(command -v "${TSN_BIN:-tsn}") || { echo 'Set TSN_BIN to the tsn executable.' >&2; exit 1; }
tsn=$(python3 -IB -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve(strict=True))' "$tsn")
TSN_HOME=$(dirname "$(dirname "$tsn")")
export TSN_HOME
export TSN_LIB=$TSN_HOME/lib TSN_NO_TELEMETRY=1
compiler=$("$tsn" --version)
echo "Building pi $version for $target with $compiler"
base=${TMPDIR:-/tmp}
work=$(mktemp -d "${base%/}/pi-tsn.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
work=$(cd "$work" && pwd -P)
export TSN_CACHE_DIR=$work/cache TSN_V2_CACHE=$work/units TSN_FORGE_RTCACHE=$work/runtime
export TMPDIR=$work/tmp
mkdir -p "$TMPDIR" "$work/stage" "$work/pi-tsn/bin" "$work/pi-tsn/libexec"
cd "$work/stage"
printf '%s\n' '{"name":"pi-tsn-staging","private":true}' >package.json
npm install --ignore-scripts --save-exact --no-audit --no-fund --registry=https://registry.npmjs.org/ \
    "@earendil-works/pi-coding-agent@$version"
# The npm package currently omits the repository's MIT license.
curl -q --proto '=https' --proto-redir '=https' -fsSL --retry 3 \
    "https://raw.githubusercontent.com/earendil-works/pi/v$version/LICENSE" -o "$work/pi-tsn/LICENSE"
cat >tsconfig.tsn.json <<'JSON'
{
  "compilerOptions": {
    "module": "NodeNext",
    "moduleResolution": "NodeNext",
    "allowJs": true,
    "target": "ES2022",
    "noEmit": true
  },
  "files": ["node_modules/@earendil-works/pi-coding-agent/dist/cli.js"],
  "include": []
}
JSON
# Dist sources are already emitted JavaScript. No build scripts or source patches.
export TSN_NO_TYPECHECK=1 CFLAGS=-ffp-contract=off RTPGO=0 V2_RTPGO=0
unset TSN_OUT TSN_V2_SPLIT TSN_BACKEND
native=$work/pi-tsn/libexec/pi
# Forge 0.7.0 passes pairs of source and output paths through xargs -I.
# BSD xargs defaults to a 255-byte substitution buffer, too small for the
# generated paths under a macOS temporary directory. Scope this to the build.
build_path=$PATH
if [[ $target == darwin-arm64 ]]; then
    mkdir "$work/xargs-bin"
    cat > "$work/xargs-bin/xargs" <<'SH'
#!/bin/sh
exec /usr/bin/xargs -S 65536 "$@"
SH
    chmod 755 "$work/xargs-bin/xargs"
    build_path="$work/xargs-bin:$PATH"
fi
PATH="$build_path" "$tsn" build --no-cache -v --backend forge --cc-flag -ffp-contract=off tsconfig.tsn.json -o "$native"
case $target in
    darwin-*)
        strip -S "$native"
        codesign --force --sign - "$native"
        codesign --verify "$native" ;;
    *) strip --strip-unneeded "$native" ;;
esac
install -m 755 "$scripts/launcher.sh" "$work/pi-tsn/bin/pi"
python3 -IB "$scripts/package.py" "$work" "$version" "$target" "$compiler" "$root/dist"
