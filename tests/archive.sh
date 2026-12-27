#!/bin/sh
# Exercise the exact installer and release archive before making it public.
set -eu
version=${1:?expected a pi version}
archive=${2:?expected the path to one archive}
base=${TMPDIR:-/tmp}
tmp=$(mktemp -d "${base%/}/pi-tsn-archive.XXXXXXXX")
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM
tmp=$(cd "$tmp" && pwd -P)
export HOME="$tmp/clean home" MOCK_RELEASE_DIR="$tmp/release" MOCK_LATEST="v$version"
export PI_OFFLINE=1
unset PI_TSN_REPO PI_TSN_BIN_DIR PI_TSN_NAME PI_TSN_VERSION PI_PACKAGE_DIR PI_CODING_AGENT_DIR
mkdir -p "$HOME" "$tmp/tools" "$MOCK_RELEASE_DIR"
cp tests/mock-download.sh "$tmp/tools/curl"
chmod +x "$tmp/tools/curl"
cp "$archive" "$MOCK_RELEASE_DIR/"
(
    cd "$MOCK_RELEASE_DIR"
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "${archive##*/}"
    else
        shasum -a 256 "${archive##*/}"
    fi
) > "$MOCK_RELEASE_DIR/SHA256SUMS"
export PATH="$tmp/tools:$HOME/.local/bin:/usr/bin:/bin"
sh < install.sh
sh < install.sh
[ "$(pi --version)" = "$version" ]
pi --help > "$tmp/help"
grep -q -- '--model' "$tmp/help"
python3 -IB tests/smoke.py "$HOME/.local/bin/pi"
python3 -IB tests/tools.py "$HOME/.local/bin/pi"
