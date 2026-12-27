#!/bin/sh
# Offline installer checks. Real launcher, fake release executable, temporary HOME.
set -eu
tests=$(CDPATH='' cd "$(dirname "$0")" && pwd)
installer=${1-"$tests/../install.sh"}
launcher=${2-"$tests/../scripts/launcher.sh"}
shell=${TEST_SH-/bin/sh}
base=${TMPDIR:-/tmp}
tmp=$(mktemp -d "${base%/}/pi-tsn-test.XXXXXXXX")
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM
unset PI_TSN_REPO PI_TSN_BIN_DIR PI_TSN_NAME PI_TSN_VERSION PI_PACKAGE_DIR MOCK_OS MOCK_ARCH
export HOME="$tmp/test home" MOCK_RELEASE_DIR="$tmp/releases" MOCK_LATEST=v1.0.0
export COPYFILE_DISABLE=1
bin=$HOME/.local/bin
link=$bin/pi
root=$HOME/.local/share/pi-tsn
pkg=$tmp/payload/pi-tsn
mkdir -p "$bin" "$tmp/tools" "$pkg/bin" "$pkg/libexec" "$pkg/share/pi/dist/modes/interactive/theme"

# Only the test process sees the two stand-ins. Never resolve a system curl or pi.
cp "$tests/mock-download.sh" "$tmp/tools/curl"
cat > "$tmp/tools/uname" <<'EOF'
#!/bin/sh
case $1 in -s) echo "${MOCK_OS-Linux}" ;; -m) echo "${MOCK_ARCH-x86_64}" ;; *) exit 1 ;; esac
EOF
chmod +x "$tmp/tools/curl" "$tmp/tools/uname"
for tool in awk cat chmod cp grep gzip ln mkdir mktemp mv readlink rm rmdir tar; do
    ln -s "$(command -v "$tool")" "$tmp/tools/$tool"
done
for tool in sha256sum shasum; do
    if command -v "$tool" >/dev/null 2>&1; then ln -s "$(command -v "$tool")" "$tmp/tools/$tool"; fi
done
export PATH="$tmp/tools:$bin"

cp "$launcher" "$pkg/bin/pi"
cat > "$pkg/libexec/pi" <<'EOF'
#!/bin/sh
set -eu
[ -f "${0%/*}/photon_rs_bg.wasm" ]
[ -f "$PI_PACKAGE_DIR/dist/modes/interactive/theme/dark.json" ]
[ -f "$PI_PACKAGE_DIR/package.json" ]
[ "$PWD" = "$EXPECTED_CWD" ]
case ${1-} in
    --args) [ "$#" = 2 ] && [ "$2" = 'one two' ] ;;
    *) cat "$PI_PACKAGE_DIR/README.md" ;;
esac
EOF
chmod +x "$pkg/bin/pi" "$pkg/libexec/pi"
export EXPECTED_CWD="$PWD"
printf 'fixture\n' > "$pkg/libexec/photon_rs_bg.wasm"
printf '{}\n' > "$pkg/share/pi/dist/modes/interactive/theme/dark.json"

sums() {
    if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi
}
make_release() {
    version=$1
    platform=${2-linux-x64}
    out=$MOCK_RELEASE_DIR/v$version
    asset=pi-tsn-$version-$platform.tar.gz
    mkdir -p "$out"
    printf '{"version":"%s"}\n' "$version" > "$pkg/share/pi/package.json"
    printf '%s\n' "$version-$platform" > "$pkg/share/pi/README.md"
    tar -czf "$out/$asset" -C "$tmp/payload" pi-tsn
    (cd "$out"; sums "$asset" > SHA256SUMS)
}
install_cli() {
    "$shell" -s -- "$@" < "$installer" >"$tmp/output" 2>"$tmp/error" || {
        cat "$tmp/error" >&2
        exit 1
    }
}
reject() {
    if "$shell" -s -- "$@" < "$installer" >"$tmp/output" 2>"$tmp/error"; then
        printf 'unexpected success: %s\n' "$*" >&2
        exit 1
    fi
    [ ! -e "$root/.install-lock" ]
    [ -s "$tmp/error" ]
    echo rejected >> "$tmp/rejected"
}

# Isolate each environment override in a subshell on shells where it persists.
# Count rejections via a file so the parent sees them too.
: > "$tmp/rejected"
make_release 1.0.0
make_release 2.0.0
install_cli
[ "$(pi)" = 1.0.0-linux-x64 ]
pi --args 'one two'
grep -Fxq 'release=typenoon/pi-tsn/v1.0.0/linux-x64' "$tmp/output"
for field in sha256 launcher_sha256 executable_sha256; do
    grep -Eq "^$field=[a-f0-9]{64}$" "$tmp/output"
done
install_cli v2.0.0
[ "$(pi)" = 2.0.0-linux-x64 ]
(PI_TSN_VERSION=2.0.0 install_cli)
mv "$tmp/releases" "$tmp/offline"
install_cli --rollback
[ "$(pi)" = 1.0.0-linux-x64 ]
install_cli --rollback
[ "$(pi)" = 2.0.0-linux-x64 ]
mv "$tmp/offline" "$tmp/releases"
echo "latest, pinned, repeat, argv, resources and offline rollback passed"

first=$root/versions/1.0.0-linux-x64
second=$root/versions/2.0.0-linux-x64
for part in bin libexec; do
    printf '\n# changed\n' >> "$first/$part/pi"
    reject --rollback
    grep -q 'checksum mismatch' "$tmp/error"
    reject v1.0.0
    grep -q 'checksum mismatch' "$tmp/error"
    [ "$(readlink "$link")" = "$second/bin/pi" ]
    cp "$pkg/$part/pi" "$first/$part/pi"
    printf '\n# changed\n' >> "$second/$part/pi"
    reject v2.0.0
    grep -q 'checksum mismatch' "$tmp/error"
    cp "$pkg/$part/pi" "$second/$part/pi"
    mv "$first/$part" "$tmp/saved"
    ln -s "$tmp/saved" "$first/$part"
    reject --rollback
    rm "$first/$part"
    mv "$tmp/saved" "$first/$part"
    chmod -x "$pkg/$part/pi"
    make_release 3.0.0
    reject 3.0.0
    [ ! -e "$root/versions/3.0.0-linux-x64" ]
    chmod +x "$pkg/$part/pi"
done
install_cli --rollback
[ "$(pi)" = 1.0.0-linux-x64 ]
install_cli 2.0.0
echo 'launcher and native binary integrity checks passed'

make_release 3.0.0
printf damage >> "$out/$asset"
reject 3.0.0
grep -q 'SHA-256 mismatch' "$tmp/error"
make_release 3.0.0
rm "$out/SHA256SUMS"
reject 3.0.0
printf "x  %s\n" "$asset" > "$out/SHA256SUMS"
reject 3.0.0
(cd "$out"; sums "$asset" "$asset" > SHA256SUMS)
reject 3.0.0
(cd "$out"; printf invalid > "$asset"; sums "$asset" > SHA256SUMS)
reject 3.0.0
ln -s target "$pkg/link"
make_release 3.0.0
reject 3.0.0
rm "$pkg/link"
ln "$pkg/bin/pi" "$pkg/other"
make_release 3.0.0
reject 3.0.0
rm "$pkg/other"
(cd "$tmp"; tar -czf "$out/$asset" payload; cd "$out"; sums "$asset" > SHA256SUMS)
reject 3.0.0
[ ! -e "$root/versions/3.0.0-linux-x64" ]
[ "$(pi)" = 2.0.0-linux-x64 ]
echo 'invalid archives and checksums preserved active release'

reject '../1.2.3'
reject 'v1.0.0/../x'
reject 1.0.0 extra
(MOCK_LATEST=vfoo/1.2.3 reject)
(PI_TSN_REPO=foo/../x reject)
(PI_TSN_NAME=../pi reject)
(PI_TSN_BIN_DIR=relative reject)
(PI_TSN_BIN_DIR="$HOME/bin/../out" reject)
(MOCK_OS=Darwin MOCK_ARCH=x86_64 reject)
[ "$(pi)" = 2.0.0-linux-x64 ]

rm "$link"
printf '#!/bin/sh\necho third-party\n' > "$link"
chmod +x "$link"
reject
grep -q 'PI_TSN_NAME=pi-tsn' "$tmp/error"
[ "$(pi)" = third-party ]
mv "$link" "$HOME/foreign"
ln -s "$HOME/foreign" "$link"
reject
[ "$(readlink "$link")" = "$HOME/foreign" ]
custom=$HOME/own/bin
(PI_TSN_BIN_DIR=$custom reject)
(PI_TSN_NAME=pi-tsn PI_TSN_BIN_DIR=$custom install_cli)
[ "$("$custom/pi-tsn")" = 1.0.0-linux-x64 ]
[ "$(pi)" = third-party ]
rm "$link"
ln -s "$HOME/missing" "$link"
reject
[ "$(readlink "$link")" = "$HOME/missing" ]
echo "command conflict, dangling link, custom bin and alias passed"

make_release 4.1.1-rc.1 darwin-arm64
if [ -x "$tmp/tools/shasum" ]; then rm -f "$tmp/tools/sha256sum"; fi
(PI_TSN_REPO=other/name PI_TSN_NAME=pi-mac MOCK_OS=Darwin MOCK_ARCH=arm64 install_cli v4.1.1-rc.1)
[ "$(pi-mac)" = 4.1.1-rc.1-darwin-arm64 ]
make_release 4.1.1 linux-arm64
(PI_TSN_NAME=pi-arm MOCK_ARCH=aarch64 install_cli 4.1.1)
[ "$(pi-arm)" = 4.1.1-linux-arm64 ]
rejected=$(awk 'END {print NR}' "$tmp/rejected")
[ "$rejected" -eq 31 ]
echo "platform selection and repository override passed ($rejected expected failures)"
