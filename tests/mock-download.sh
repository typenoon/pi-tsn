#!/bin/sh
# Offline-only fixture. Set MOCK_RELEASE_DIR to a flat directory of release assets.
# For multiple versions, use <MOCK_RELEASE_DIR>/vX.Y.Z/(SHA256SUMS, ...).
set -eu
dest='' url='' effective=0
while [ "$#" -gt 0 ]; do
    case "$1" in
        -o) shift; dest=$1 ;;
        -w) shift; [ "$1" = '%{url_effective}' ]; effective=1 ;;
        --proto|--proto-redir) shift; [ "$1" = '=https' ] ;;
        --retry) shift ;;
        -q|-fsSL|-I) ;;
        https://*) url=$1 ;;
        *) echo "Fixture only accepts HTTPS GitHub downloads" >&2; exit 64 ;;
    esac
    shift
done
base=https://github.com/${PI_TSN_REPO-typenoon/pi-tsn}/releases
if [ "$url" = "$base/latest" ] && [ "$effective" = 1 ]; then
    printf '%s' "$base/tag/${MOCK_LATEST:?expected vX.Y.Z}"
    exit 0
fi
case $url in "$base"/download/v*/*) ;; *) echo "unexpected request $url" >&2; exit 22 ;; esac
path=${url#"$base"/download/}
dir=${MOCK_RELEASE_DIR:?}
if [ -d "$dir/${path%/*}" ]; then dir=$dir/${path%/*}; fi
cp "$dir/${path##*/}" "$dest"
