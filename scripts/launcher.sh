#!/bin/sh
# Locate the release through an absolute or relative link without changing the project's cwd.
set -eu
self=$0
case $self in
    /*) ;;
    *) self=$PWD/$self ;;
esac
count=0
while [ -L "$self" ]; do
    count=$((count + 1))
    [ "$count" -le 40 ] || { echo 'Too many pi symlinks' >&2; exit 1; }
    next=$(readlink "$self")
    case $next in
        /*) self=$next ;;
        *) self=${self%/*}/$next ;;
    esac
done
prefix=$(CDPATH='' cd -P "${self%/*}/.." && pwd -P)
export PI_PACKAGE_DIR="${PI_PACKAGE_DIR:-$prefix/share/pi}"
exec "$prefix/libexec/pi" "$@"
