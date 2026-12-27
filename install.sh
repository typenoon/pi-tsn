#!/bin/sh
# Install with curl -fsSL https://raw.githubusercontent.com/typenoon/pi-tsn/main/install.sh | sh
# The final main call keeps an incomplete download from starting the installation.
set -eu

fail() { printf 'pi-tsn: %s\n' "$*" >&2; exit 1; }
conflict() { fail "$1 is already in use. Choose a free name with PI_TSN_NAME=pi-tsn or another alias."; }
download() { curl -q --proto '=https' --proto-redir '=https' -fsSL --retry 2 "$@"; }

digest() {
    if command -v sha256sum >/dev/null 2>&1; then
        result=$(sha256sum) || return 1
    else
        result=$(shasum -a 256) || return 1
    fi
    printf '%s\n' "${result%% *}"
}

valid_version() {
    case $1 in ''|*[!0-9A-Za-z.-]*) return 1 ;; esac
    [ "${#1}" -le 96 ] &&
        printf '%s\n' "$1" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-[A-Za-z0-9]+([.-][A-Za-z0-9]+)*)?$'
}

# Never replace a link merely because its name is "pi".
owned() {
    valid_version "$1" || return 1
    dir=$versions/$1-$platform
    [ -d "$dir" ] && [ ! -L "$dir" ] && [ ! -L "$dir/bin" ] &&
        [ -f "$dir/bin/pi" ] && [ -x "$dir/bin/pi" ] && [ ! -L "$dir/bin/pi" ] &&
        [ -f "$dir/.pi-tsn-install" ] && [ ! -L "$dir/.pi-tsn-install" ] &&
        grep -Fxq "release=$repo/v$1/$platform" "$dir/.pi-tsn-install"
}

# Check both files in the launch chain, including their immediate directories.
payload_hashes() {
    for part in bin libexec; do
        file=$1/$part/pi
        [ ! -L "$1/$part" ] && [ ! -L "$file" ] && [ -f "$file" ] && [ -x "$file" ] ||
            fail "expected an executable regular file at $part/pi"
        hash=$(digest < "$file") || fail "cannot hash $part/pi"
        case $part in
            bin) printf 'launcher_sha256=%s\n' "$hash" ;;
            libexec) printf 'executable_sha256=%s\n' "$hash" ;;
        esac
    done
}

unpack() {
    download -o "$work/archive" "$release/$asset"
    [ "$(digest < "$work/archive")" = "$expected" ] || fail "SHA-256 mismatch for $asset"
    # This project ships a self-contained tree of plain files and directories only.
    tar -tzf "$work/archive" > "$work/paths"
    tar -tvzf "$work/archive" > "$work/types"
    awk '!/^pi-tsn(\/|$)/ || /(^|\/)\.\.(\/|$)/ {exit 1}' "$work/paths" || fail "unexpected archive path"
    awk '!/^[-d]/ {exit 1}' "$work/types" || fail "unexpected archive file type"
    tar -xozf "$work/archive" -C "$work"
    {
        printf 'release=%s/v%s/%s\n' "$repo" "$version" "$platform"
        printf 'asset=%s\nsha256=%s\n' "$asset" "$expected"
        payload_hashes "$work/pi-tsn"
    } > "$work/pi-tsn/.pi-tsn-install"
    mv "$work/pi-tsn" "$dest"
}

cleanup() {
    if [ -n "$links" ]; then rm -rf "$links"; fi
    if [ -n "$work" ]; then rm -rf "$work"; fi
    rmdir "$root/.install-lock"
}

main() {
    case ${1-} in
        -h|--help)
            echo 'Usage: sh install.sh [latest | vX.Y.Z | --rollback]'
            echo 'Set PI_TSN_VERSION, PI_TSN_NAME (default pi), PI_TSN_BIN_DIR (default ~/.local/bin), or PI_TSN_REPO.'
            exit 0 ;;
    esac
    [ "$#" -le 1 ] || fail "expected one version or --rollback"
    requested=${1-${PI_TSN_VERSION-latest}}
    name=${PI_TSN_NAME-pi}
    repo=${PI_TSN_REPO-typenoon/pi-tsn}
    bin=${PI_TSN_BIN_DIR-${HOME-}/.local/bin}
    case "$name" in ''|[!A-Za-z0-9]*|*[!A-Za-z0-9_.-]*) fail "invalid command name" ;; esac
    [ "${#name}" -le 64 ] || fail "command name too long"
    case "$repo" in *[!A-Za-z0-9_./-]*) fail "invalid repository" ;; esac
    printf '%s\n' "$repo" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9_.-]*$' || fail "invalid repository"
    for path in "${HOME-}" "$bin"; do
        case "$path/" in /|*//*|*/../*|*/./*|*:*|*[[:cntrl:]]*) fail "unsafe directory" ;;
            /*) ;; *) fail "expected an absolute directory" ;;
        esac
    done
    root=$HOME/.local/share/pi-tsn
    versions=$root/versions
    link=$bin/$name
    case "$(uname -s)-$(uname -m)" in
        Linux-x86_64|Linux-amd64) platform=linux-x64 ;;
        Linux-aarch64|Linux-arm64) platform=linux-arm64 ;;
        Darwin-arm64|Darwin-aarch64) platform=darwin-arm64 ;;
        *) fail "supported builds: Linux x64/arm64 and macOS arm64" ;;
    esac

    found=$(command -v "$name" || :)
    [ -z "$found" ] || [ "$found" = "$link" ] || conflict "$found"
    old=
    if [ -L "$link" ]; then
        current=$(readlink "$link") || conflict "$link"
        old=${current#"$versions"/}
        old=${old%-"$platform"/bin/pi}
        [ "$current" = "$versions/$old-$platform/bin/pi" ] || conflict "$link"
        owned "$old" || conflict "$link"
    elif [ -e "$link" ]; then
        conflict "$link"
    fi

    unset TAR_OPTIONS GZIP
    umask 022
    [ ! -L "$root" ] && [ ! -L "$versions" ] || fail "unexpected symlink in installation root"
    mkdir -p "$versions"
    mkdir "$root/.install-lock" || fail "check $root/.install-lock for another install"
    links='' work=''
    trap cleanup 0
    trap 'exit 1' HUP INT TERM
    work=$(mktemp -d "$root/.stage.XXXXXXXX")
    id=$(printf '%s' "$link" | digest)
    previous=$root/.previous-$id
    base=https://github.com/$repo/releases

    if [ "$requested" = --rollback ]; then
        [ -n "$old" ] && [ -f "$previous" ] && [ ! -L "$previous" ] || fail "no previous install for $link"
        version=$(cat "$previous")
        owned "$version" || fail "previous install unavailable"
    else
        if [ "$requested" = latest ]; then
            url=$(download -I -o /dev/null -w '%{url_effective}' "$base/latest")
            case "$url" in "$base"/tag/v*) requested=${url#"$base"/tag/} ;; *) fail "cannot resolve latest release" ;; esac
        fi
        version=${requested#v}
        valid_version "$version" || fail "invalid version"
    fi
    dest=$versions/$version-$platform
    release=$base/download/v$version
    asset=pi-tsn-$version-$platform.tar.gz
    if [ "$requested" != --rollback ]; then
        download -o "$work/sums" "$release/SHA256SUMS"
        expected=$(awk -v file="$asset" '$2==file || $2=="*" file {
            if (NF!=2 || length($1)!=64 || $1 !~ /^[0-9A-Fa-f]+$/) exit 1
            n++; print tolower($1)
        } END {if(n!=1)exit 1}' "$work/sums") || fail "missing or invalid checksum for $asset"
        if [ -e "$dest" ] || [ -L "$dest" ]; then
            owned "$version" || fail "unmanaged installation at $dest"
            grep -Fxq "sha256=$expected" "$dest/.pi-tsn-install" || fail "conflicting installation at $dest"
        else
            unpack
        fi
    fi
    checked=$(payload_hashes "$dest")
    recorded=$(grep -E '^(launcher|executable)_sha256=' "$dest/.pi-tsn-install" || :)
    [ "$checked" = "$recorded" ] || fail "installed launcher or native executable checksum mismatch"

    if [ "$old" != "$version" ]; then
        mkdir -p "$bin"
        if [ -z "$old" ]; then
            [ ! -e "$link" ] && [ ! -L "$link" ] || conflict "$link"
            ln -s "$dest/bin/pi" "$link"
        else
            links=$(mktemp -d "$bin/.pi-tsn.XXXXXXXX")
            ln -s "$dest/bin/pi" "$links/new"
            printf '%s\n' "$old" > "$work/previous"
            [ "$(readlink "$link")" = "$current" ] || conflict "$link"
            mv -f "$work/previous" "$previous"
            mv -f "$links/new" "$link"
        fi
    fi
    printf 'Installed %s -> %s/bin/pi\n' "$link" "$dest"
    cat "$dest/.pi-tsn-install"
    case ":${PATH-}:" in *":$bin:"*) ;; *) printf 'Add %s to PATH before using %s.\n' "$bin" "$name" ;; esac
}

main "$@"
